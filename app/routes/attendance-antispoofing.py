from flask import Blueprint, jsonify, request
from flask_cors import cross_origin
from app.models.attendance_models import Presensi
from app.models.class_models import MahasiswaKelas
from app.models.user_models import Mahasiswa
from app.models.subject_models import MataKuliah
from app.models.class_models import Kelas, KelasMataKuliah
from app.routes.auth import token_required
from app import db
from datetime import datetime, date
import calendar
import cv2
import numpy as np
import base64
import threading
import time
import torch
from insightface.app import FaceAnalysis
import psutil
import gc
import logging
import traceback
import os
import pickle
from collections import deque

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Global variables untuk camera management (tambahkan di bagian global variables)
attendance_camera_lock = threading.Lock()
attendance_current_video = None
attendance_camera_initialized = False
face_app = None

# Global variables for anti-spoofing
frame_history = deque(maxlen=15)  # Store last 10 frames for motion analysis
liveness_score_threshold = 0.7    # Threshold for liveness detection

attendance_bp = Blueprint('presensi', __name__)

# ANTI SPOOFING
def calculate_texture_lbp(image):
    """Enhanced Local Binary Pattern for texture analysis - STRICT PHOTO DETECTION"""
    try:
        # Convert to grayscale if needed
        if len(image.shape) == 3:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image
        
        # Ensure minimum face size for reliable analysis
        if gray.shape[0] < 80 or gray.shape[1] < 80:
            return 0.15  # Very low score for small faces
        
        # Enhanced LBP parameters for better discrimination
        radius = 3  # Increased radius for more detailed patterns
        n_points = 8 * radius
        
        # Calculate LBP with enhanced parameters
        lbp = np.zeros_like(gray, dtype=np.uint8)
        
        for i in range(radius, gray.shape[0] - radius):
            for j in range(radius, gray.shape[1] - radius):
                center = int(gray[i, j])
                binary = 0
                
                for k in range(n_points):
                    angle = 2 * np.pi * k / n_points
                    x = int(i + radius * np.cos(angle))
                    y = int(j + radius * np.sin(angle))
                    
                    if 0 <= x < gray.shape[0] and 0 <= y < gray.shape[1]:
                        if int(gray[x, y]) >= center:
                            binary |= (1 << k)
                
                lbp[i, j] = binary
        
        # Calculate histogram with finer granularity
        hist = cv2.calcHist([lbp], [0], None, [256], [0, 256])
        hist = hist.flatten()
        hist = hist / (np.sum(hist) + 1e-10)
        
        # Calculate multiple texture metrics
        entropy = -np.sum(hist * np.log2(hist + 1e-10))
        uniformity = np.sum(hist**2)  # Energy/uniformity measure
        
        # NEW: Calculate pattern uniformity (real faces have more uniform patterns)
        uniform_patterns = 0
        for i in range(256):
            binary_str = format(i, '08b')
            transitions = sum(1 for j in range(8) if binary_str[j] != binary_str[(j+1)%8])
            if transitions <= 2:  # Uniform patterns have <= 2 transitions
                uniform_patterns += hist[i]
        
        # STRICT LOGIC: Photos have irregular patterns and high entropy
        normalized_entropy = min(max(entropy / 8.0, 0.0), 1.0)
        
        # Real faces should have:
        # - Lower entropy (more predictable patterns)
        # - Higher uniformity
        # - More uniform LBP patterns
        
        # VERY STRICT: Photos typically have entropy > 0.6, real faces < 0.5
        if normalized_entropy > 0.6:  # Clear photo indicator
            return max(0.05, 0.3 - normalized_entropy)  # Very low score
        elif normalized_entropy > 0.5:  # Suspicious range
            return max(0.1, 0.4 - normalized_entropy)
        elif uniformity < 0.01:  # Too much variation = likely photo
            return max(0.1, uniformity * 20)
        elif uniform_patterns < 0.3:  # Not enough uniform patterns
            return max(0.15, uniform_patterns * 1.5)
        else:
            # Good indicators for real face
            base_score = min(0.8, 0.4 + (0.6 - normalized_entropy) + uniformity * 5 + uniform_patterns)
            return min(base_score, 0.85)  # Cap at 0.85 to require other checks too
            
    except Exception as e:
        logger.error(f"Error in enhanced texture analysis: {e}")
        return 0.1  # Very low score on error
       
def detect_motion_patterns(current_frame, frame_history):
    """Enhanced motion detection with stricter static image detection"""
    try:
        if len(frame_history) < 5:  # Need more frames for reliable motion analysis
            return 0.1  # Very low score for insufficient frames
        
        # Convert to grayscale
        if len(current_frame.shape) == 3:
            current_gray = cv2.cvtColor(current_frame, cv2.COLOR_BGR2GRAY)
        else:
            current_gray = current_frame
        
        motion_scores = []
        variance_scores = []
        recent_frames = list(frame_history)[-5:]  # Use more frames
        
        # Calculate motion between consecutive frames
        for i, prev_frame in enumerate(recent_frames):
            try:
                if len(prev_frame.shape) == 3:
                    prev_gray = cv2.cvtColor(prev_frame, cv2.COLOR_BGR2GRAY)
                else:
                    prev_gray = prev_frame
                
                if prev_gray.shape != current_gray.shape:
                    prev_gray = cv2.resize(prev_gray, (current_gray.shape[1], current_gray.shape[0]))
                
                # Multiple motion detection methods
                diff = cv2.absdiff(current_gray, prev_gray)
                
                # Apply Gaussian blur to reduce noise
                diff_blur = cv2.GaussianBlur(diff, (5, 5), 0)
                
                # Calculate different motion metrics
                mean_diff = np.mean(diff_blur)
                std_diff = np.std(diff_blur)
                
                # Edge-based motion detection
                edges_current = cv2.Canny(current_gray, 50, 150)
                edges_prev = cv2.Canny(prev_gray, 50, 150)
                edge_diff = cv2.absdiff(edges_current, edges_prev)
                edge_motion = np.mean(edge_diff)
                
                motion_scores.append(float(mean_diff))
                variance_scores.append(float(std_diff))
                
                # Weight recent frames more heavily
                weight = (i + 1) / len(recent_frames)
                motion_scores[-1] *= weight
                variance_scores[-1] *= weight
                
            except Exception as e:
                logger.error(f"Motion detection frame comparison error: {e}")
                continue
        
        if not motion_scores:
            return 0.05
        
        avg_motion = np.mean(motion_scores)
        avg_variance = np.mean(variance_scores)
        
        # MUCH STRICTER MOTION REQUIREMENTS
        # Static photos/screens have virtually ZERO motion
        if avg_motion < 1.0:  # Almost no motion = definitely static
            return max(0.05, avg_motion / 10.0)  # Very low score
        elif avg_motion < 2.0:  # Very little motion = likely static
            return max(0.1, avg_motion / 8.0)
        elif 2.0 <= avg_motion <= 8.0:  # Acceptable natural motion range
            base_score = min(avg_motion / 6.0, 0.7)
            # Bonus for consistent variance (natural micro-movements)
            if avg_variance > 1.0:
                base_score = min(base_score + 0.2, 0.8)
            return base_score
        elif 8.0 < avg_motion <= 20.0:  # Higher motion but still acceptable
            return max(0.4, 0.8 - (avg_motion - 8.0) / 30.0)
        else:  # Too much motion = camera shake or other issues
            return max(0.2, 0.6 - (avg_motion - 20.0) / 40.0)
        
    except Exception as e:
        logger.error(f"Error in enhanced motion detection: {e}")
        return 0.05
     
def analyze_color_distribution(face_region):
    """Enhanced color analysis with stricter photo detection"""
    try:
        if face_region.shape[0] < 40 or face_region.shape[1] < 40:
            return 0.2
        
        # Convert to multiple color spaces for comprehensive analysis
        hsv = cv2.cvtColor(face_region, cv2.COLOR_BGR2HSV)
        lab = cv2.cvtColor(face_region, cv2.COLOR_BGR2LAB)
        
        # Enhanced skin tone analysis in HSV
        # Multiple skin tone ranges for better coverage
        skin_masks = []
        
        # Light skin
        lower_skin1 = np.array([0, 20, 70])
        upper_skin1 = np.array([20, 255, 255])
        skin_masks.append(cv2.inRange(hsv, lower_skin1, upper_skin1))
        
        # Medium skin
        lower_skin2 = np.array([0, 25, 50])
        upper_skin2 = np.array([25, 255, 200])
        skin_masks.append(cv2.inRange(hsv, lower_skin2, upper_skin2))
        
        # Combine skin masks
        combined_skin_mask = skin_masks[0]
        for mask in skin_masks[1:]:
            combined_skin_mask = cv2.bitwise_or(combined_skin_mask, mask)
        
        skin_ratio = np.sum(combined_skin_mask > 0) / (face_region.shape[0] * face_region.shape[1])
        
        # Skin tone score with stricter requirements
        if 0.25 <= skin_ratio <= 0.65:  # Good skin tone range
            skin_score = min(0.7, skin_ratio + 0.2)
        elif 0.15 <= skin_ratio < 0.25:  # Marginal
            skin_score = 0.3
        else:
            skin_score = 0.15  # Poor skin tone = likely not real face
        
        # Enhanced color variance analysis
        b, g, r = cv2.split(face_region)
        
        # Calculate multiple variance metrics
        std_b = float(np.std(b.astype(np.float32)))
        std_g = float(np.std(g.astype(np.float32)))
        std_r = float(np.std(r.astype(np.float32)))
        
        # Color channel correlation (photos often have unnatural correlations)
        corr_bg = np.corrcoef(b.flatten(), g.flatten())[0, 1]
        corr_br = np.corrcoef(b.flatten(), r.flatten())[0, 1]
        corr_gr = np.corrcoef(g.flatten(), r.flatten())[0, 1]
        
        avg_correlation = abs(corr_bg) + abs(corr_br) + abs(corr_gr)
        
        avg_std = (std_b + std_g + std_r) / 3.0
        
        # STRICTER variance requirements
        if avg_std < 8.0:  # Too little variance = likely flat printed photo
            variance_score = max(0.05, avg_std / 20.0)
        elif avg_std < 12.0:  # Still suspicious
            variance_score = max(0.15, avg_std / 15.0)
        elif 12.0 <= avg_std <= 35.0:  # Good variance range for real faces
            variance_score = min(0.7, avg_std / 30.0)
        else:  # Too much variance = over-processed or noisy
            variance_score = max(0.3, 0.8 - (avg_std - 35.0) / 40.0)
        
        # Penalty for unnatural color correlations (typical in photos)
        if avg_correlation > 2.5:  # Too high correlation = processed image
            correlation_penalty = 0.8
        else:
            correlation_penalty = 1.0
        
        # Lab color space analysis (better for skin detection)
        l_channel = lab[:,:,0]
        a_channel = lab[:,:,1]
        b_channel = lab[:,:,2]
        
        # Natural skin should have specific ranges in Lab space
        l_mean = np.mean(l_channel)
        a_mean = np.mean(a_channel)
        b_mean = np.mean(b_channel)
        
        # Check if Lab values are in natural skin range
        lab_score = 1.0
        if l_mean < 30 or l_mean > 200:  # Lightness out of skin range
            lab_score *= 0.7
        if a_mean < 120 or a_mean > 150:  # a* channel out of skin range  
            lab_score *= 0.8
        if b_mean < 110 or b_mean > 140:  # b* channel out of skin range
            lab_score *= 0.8
        
        # Combine all scores with stricter weighting
        final_score = (
            skin_score * 0.3 + 
            variance_score * 0.4 + 
            lab_score * 0.3
        ) * correlation_penalty
        
        return float(max(min(final_score, 0.75), 0.05))  # Cap max score to require other checks
        
    except Exception as e:
        logger.error(f"Error in enhanced color analysis: {e}")
        return 0.2
    
def detect_screen_moire(face_region):
    """Enhanced moire/screen pattern detection with FFT analysis"""
    try:
        if len(face_region.shape) == 3:
            gray = cv2.cvtColor(face_region, cv2.COLOR_BGR2GRAY)
        else:
            gray = face_region
        
        if gray.shape[0] < 40 or gray.shape[1] < 40:
            return 0.3
        
        # Multiple frequency domain analysis
        # 1. FFT analysis for periodic patterns (screen refresh, print patterns)
        f_transform = np.fft.fft2(gray.astype(np.float32))
        f_shift = np.fft.fftshift(f_transform)
        magnitude_spectrum = np.log(np.abs(f_shift) + 1)
        
        # Look for strong periodic components (typical in screens/photos)
        rows, cols = gray.shape
        crow, ccol = rows // 2, cols // 2
        
        # Create masks for different frequency ranges
        # High frequency mask (noise, artifacts)
        high_freq_mask = np.zeros((rows, cols), np.uint8)
        cv2.circle(high_freq_mask, (ccol, crow), min(rows, cols) // 6, 255, -1)
        high_freq_mask = 255 - high_freq_mask
        
        # Calculate energy in high frequencies
        high_freq_energy = np.sum(magnitude_spectrum * (high_freq_mask / 255.0))
        total_energy = np.sum(magnitude_spectrum)
        high_freq_ratio = high_freq_energy / (total_energy + 1e-10)
        
        # 2. Enhanced gradient analysis
        # Sobel gradients with different kernel sizes
        grad_x3 = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
        grad_y3 = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
        grad_x5 = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=5)
        grad_y5 = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=5)
        
        grad_magnitude3 = np.sqrt(grad_x3**2 + grad_y3**2)
        grad_magnitude5 = np.sqrt(grad_x5**2 + grad_y5**2)
        
        mean_grad3 = float(np.mean(grad_magnitude3))
        std_grad3 = float(np.std(grad_magnitude3))
        mean_grad5 = float(np.mean(grad_magnitude5))
        
        # 3. Pattern regularity detection
        # Look for regular grid patterns (typical in digital displays)
        # Autocorrelation to detect repeating patterns
        normalized = (gray - np.mean(gray)) / (np.std(gray) + 1e-10)
        autocorr = cv2.filter2D(normalized, -1, normalized)
        autocorr_std = np.std(autocorr)
        
        # Photos/screens often show:
        # - High frequency artifacts (compression, print dots, screen pixels)
        # - Regular patterns in autocorrelation
        # - Unnatural gradient distributions
        
        # STRICT SCORING LOGIC
        score = 0.7  # Base score
        
        # Penalty for high frequency artifacts (photos/screens)
        if high_freq_ratio > 0.15:
            score *= max(0.3, 1.0 - (high_freq_ratio - 0.15) * 3)
        
        # Penalty for artificial gradients
        if mean_grad3 > 30 or std_grad3 > 25:
            score *= max(0.4, 1.0 - (mean_grad3 - 30) / 50.0)
        
        # Penalty for too much gradient variation between scales
        grad_scale_diff = abs(mean_grad3 - mean_grad5)
        if grad_scale_diff > 10:
            score *= max(0.5, 1.0 - grad_scale_diff / 40.0)
        
        # Penalty for high autocorrelation (regular patterns)
        if autocorr_std > 0.8:
            score *= max(0.4, 1.0 - (autocorr_std - 0.8))
        
        # Bonus for natural, smooth gradients (real faces)
        if 10 <= mean_grad3 <= 25 and 8 <= std_grad3 <= 20:
            score = min(score * 1.1, 0.8)
        
        return float(max(min(score, 0.8), 0.1))
        
    except Exception as e:
        logger.error(f"Error in enhanced moire detection: {e}")
        return 0.3
     
def calculate_face_depth_estimation(face_region):
    """Enhanced depth estimation with multiple techniques"""
    try:
        if len(face_region.shape) == 3:
            gray = cv2.cvtColor(face_region, cv2.COLOR_BGR2GRAY)
        else:
            gray = face_region
        
        if gray.shape[0] < 40 or gray.shape[1] < 40:
            return 0.3
        
        # 1. Enhanced edge-based depth estimation
        # Apply multiple edge detection methods
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
        enhanced = clahe.apply(gray)
        
        # Canny edges with multiple thresholds
        edges1 = cv2.Canny(enhanced, 30, 80)
        edges2 = cv2.Canny(enhanced, 50, 120)
        edges3 = cv2.Canny(enhanced, 80, 160)
        
        edge_density1 = np.sum(edges1 > 0) / (edges1.shape[0] * edges1.shape[1])
        edge_density2 = np.sum(edges2 > 0) / (edges2.shape[0] * edges2.shape[1])
        edge_density3 = np.sum(edges3 > 0) / (edges3.shape[0] * edges3.shape[1])
        
        # 2. Laplacian variance (focus measure)
        laplacian = cv2.Laplacian(gray, cv2.CV_64F)
        laplacian_var = np.var(laplacian)
        
        # 3. Gradient-based focus measure
        grad_x = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
        grad_y = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
        gradient_magnitude = np.sqrt(grad_x**2 + grad_y**2)
        gradient_focus = np.mean(gradient_magnitude**2)
        
        # 4. Texture analysis for depth
        # Real 3D faces have natural texture variations
        # Photos are often flatter with less natural texture depth
        rows, cols = gray.shape
        block_size = min(rows, cols) // 8
        texture_variances = []
        
        for i in range(0, rows - block_size, block_size):
            for j in range(0, cols - block_size, block_size):
                block = gray[i:i+block_size, j:j+block_size]
                texture_variances.append(np.var(block))
        
        texture_consistency = np.std(texture_variances)
        
        # STRICT DEPTH SCORING
        score = 0.5  # Base score
        
        # Real faces should have balanced edge densities across thresholds
        if 0.08 <= edge_density1 <= 0.25 and 0.04 <= edge_density2 <= 0.15:
            score += 0.2
        elif edge_density1 < 0.03 or edge_density2 < 0.02:  # Too few edges = flat
            score *= 0.4
        elif edge_density1 > 0.4 or edge_density2 > 0.3:  # Too many edges = processed
            score *= 0.5
        
        # Laplacian variance indicates focus/depth
        if 200 <= laplacian_var <= 2000:  # Good focus range for real faces
            score += 0.15
        elif laplacian_var < 100:  # Too low = out of focus or flat
            score *= 0.3
        elif laplacian_var > 3000:  # Too high = over-sharpened
            score *= 0.6
        
        # Gradient focus measure
        if 500 <= gradient_focus <= 5000:  # Natural gradient range
            score += 0.1
        elif gradient_focus < 200:  # Too low = flat image
            score *= 0.4
        
        # Texture consistency (real faces have consistent texture)
        if 50 <= texture_consistency <= 200:  # Good texture variation
            score += 0.1
        elif texture_consistency > 300:  # Too inconsistent = artificial
            score *= 0.7
        
        return float(max(min(score, 0.8), 0.1))
            
    except Exception as e:
        logger.error(f"Error in enhanced depth estimation: {e}")
        return 0.2

def perform_liveness_detection(face_region, current_frame):
    """STRICTLY ENHANCED liveness detection with multiple validation layers"""
    global frame_history
    
    try:
        # Add current frame to history
        frame_history.append(current_frame.copy())
        
        scores = {}
        
        # Calculate individual scores with enhanced methods
        texture_score = calculate_texture_lbp(face_region)
        motion_score = detect_motion_patterns(current_frame, frame_history)
        color_score = analyze_color_distribution(face_region)
        moire_score = detect_screen_moire(face_region)
        depth_score = calculate_face_depth_estimation(face_region)
        
        # Store scores (ensure all are Python floats)
        scores['texture'] = float(texture_score)
        scores['motion'] = float(motion_score)
        scores['color'] = float(color_score)
        scores['moire'] = float(moire_score)
        scores['depth'] = float(depth_score)
        
        # MUCH STRICTER weighted combination
        # Motion is critical - without natural motion, it's definitely not live
        weights = {
            'texture': 0.08,   # Reduced - less reliable alone
            'motion': 0.60,    # HEAVILY weighted - most important
            'color': 0.15,     # Important for skin detection  
            'moire': 0.10,     # Good for screen/photo detection
            'depth': 0.07      # Supplementary depth cues
        }
        
        final_score = sum(scores[key] * weights[key] for key in scores.keys())
        
        # STRICT ENFORCEMENT RULES - Multiple failure conditions
        
        # Rule 1: Motion is absolutely critical
        if scores['motion'] < 0.2:
            final_score = min(final_score * 0.2, 0.3)  # Severe penalty
            logger.warning(f"ANTI-SPOOFING: Motion too low ({scores['motion']:.3f}) - likely static image")
        
        # Rule 2: Multiple indicators must pass minimum thresholds
        passing_scores = sum(1 for score in scores.values() if score > 0.4)
        if passing_scores < 2:  # Need at least 2 good indicators
            final_score = min(final_score * 0.4, 0.4)
            logger.warning(f"ANTI-SPOOFING: Only {passing_scores} indicators passed threshold")
        
        # Rule 3: Critical combination failures
        if scores['motion'] < 0.3 and scores['texture'] < 0.3:
            final_score = min(final_score * 0.3, 0.3)
            logger.warning("ANTI-SPOOFING: Both motion and texture failed - definite static image")
        
        if scores['color'] < 0.25 and scores['depth'] < 0.3:
            final_score = min(final_score * 0.5, 0.5)
            logger.warning("ANTI-SPOOFING: Color and depth analysis failed - unnatural image")
        
        # Rule 4: Bonus for consistently good scores (real faces)
        excellent_scores = sum(1 for score in scores.values() if score > 0.6)
        if excellent_scores >= 3 and scores['motion'] > 0.5:
            final_score = min(final_score * 1.1, 1.0)  # Small bonus
        
        # Ensure final_score is Python float and within bounds
        final_score = float(max(min(final_score, 1.0), 0.0))
        
        logger.info(f"ENHANCED Liveness scores: {scores}")
        logger.info(f"Final liveness score: {final_score:.4f} (threshold: {liveness_score_threshold})")
        
        return final_score, scores
        
    except Exception as e:
        logger.error(f"Error in enhanced liveness detection: {e}")
        return float(0.1), {}

def validate_multiple_live_faces(face_regions_data, frame_history_count):
    """Additional validation layer for multiple live face detection"""
    validated_faces = []
    
    for face_data in face_regions_data:
        face_region = face_data['face_region']
        motion_score = face_data['motion_score'] 
        overall_score = face_data['overall_score']
        bbox = face_data['bbox']
        
        # Must have sufficient frame history for motion analysis
        if frame_history_count < 5:
            logger.warning(f"VALIDATION: Insufficient frames ({frame_history_count}) for reliable analysis")
            face_data['validation_result'] = {
                'passed': False,
                'reason': "Need more frames for motion analysis"
            }
            continue
        
        # Motion score is absolutely critical
        if motion_score < 0.25:
            logger.warning(f"VALIDATION: Motion score too low ({motion_score:.3f}) - static image detected")
            face_data['validation_result'] = {
                'passed': False,
                'reason': "Static image detected - no natural motion"
            }
            continue
        
        # Overall score must meet threshold
        if overall_score < liveness_score_threshold:
            logger.warning(f"VALIDATION: Overall score ({overall_score:.3f}) below threshold ({liveness_score_threshold})")
            face_data['validation_result'] = {
                'passed': False,
                'reason': f"Anti-spoofing score {overall_score:.3f} below required {liveness_score_threshold}"
            }
            continue
        
        # Additional face region validation
        if face_region.shape[0] < 60 or face_region.shape[1] < 60:
            logger.warning("VALIDATION: Face region too small for reliable analysis")
            face_data['validation_result'] = {
                'passed': False,
                'reason': "Face too small for reliable liveness detection"
            }
            continue
        
        # All checks passed
        face_data['validation_result'] = {
            'passed': True,
            'reason': "Live face validated successfully"
        }
        validated_faces.append(face_data)
    
    return validated_faces

# INITIALIZE MODELS
def init_face_recognition_models():
    """Initializes face recognition models if not already initialized."""
    global face_app
    if face_app is None:
        try:
            logger.info("Initializing InsightFace model...")
            face_app = FaceAnalysis(name='buffalo_s', providers=['CUDAExecutionProvider', 'CPUExecutionProvider'])
            face_app.prepare(ctx_id=0, det_size=(320, 320))
            logger.info("InsightFace model initialized successfully.")
            return True
        except Exception as e:
            logger.error(f"Error initializing InsightFace model: {e}")
            face_app = None
            return False
    return True

@attendance_bp.route('/list', methods=['GET'])
@token_required
def get_attendance_list(current_user):
    """Get attendance list with optional filters - FIXED VERSION"""
    try:
        # Get query parameters from the request URL
        mahasiswa_id = request.args.get('mahasiswa_id')
        kelas_id = request.args.get('kelas_id')
        mata_kuliah_id = request.args.get('mata_kuliah_id')
        mata_kuliah_kode = request.args.get('mata_kuliah_kode')
        kelas_mata_kuliah_id = request.args.get('kelas_mata_kuliah_id')
        tanggal = request.args.get('tanggal')
        status_kehadiran = request.args.get('status_kehadiran')
        pertemuan = request.args.get('pertemuan')
        
        # PENTING: Filter berdasarkan dosen yang sedang login
        # Hanya tampilkan presensi untuk mata kuliah yang diajar oleh dosen ini
        if hasattr(current_user, 'dosen_id'):
            dosen_id = current_user.dosen_id
        elif hasattr(current_user, 'role') and current_user.role == 'dosen':
            dosen_id = current_user.id
        else:
            return jsonify({
                'message': 'Akses ditolak: Hanya dosen yang dapat melihat data presensi',
                'presensi': [],
                'total': 0
            }), 403
        
        # SIMPLE APPROACH: Query dengan subquery untuk menghindari complex joins
        # 1. Get mata kuliah IDs untuk dosen ini
        mata_kuliah_ids = db.session.query(MataKuliah.id).filter(
            MataKuliah.dosen_id == dosen_id
        ).all()
        mata_kuliah_ids = [mk.id for mk in mata_kuliah_ids]
        
        if not mata_kuliah_ids:
            return jsonify({
                'message': 'Tidak ada mata kuliah untuk dosen ini',
                'presensi': [],
                'total': 0
            }), 200
        
        # 2. Base query dengan filter mata kuliah
        query = db.session.query(Presensi).filter(
            Presensi.mata_kuliah_id.in_(mata_kuliah_ids)
        )
        
        # 3. Apply filters secara bertahap
        if mata_kuliah_kode:
            mk = db.session.query(MataKuliah).filter_by(kode=mata_kuliah_kode).first()
            if mk and mk.dosen_id == dosen_id:
                query = query.filter(Presensi.mata_kuliah_id == mk.id)
            else:
                return jsonify({
                    'message': 'Mata kuliah tidak ditemukan atau bukan milik dosen ini',
                    'presensi': [],
                    'total': 0
                }), 404
        
        if kelas_mata_kuliah_id:
            # Validate kelas_mata_kuliah
            kmk = db.session.query(KelasMataKuliah).filter_by(id=kelas_mata_kuliah_id).first()
            if kmk and kmk.mata_kuliah_id in mata_kuliah_ids:
                query = query.filter(
                    db.and_(
                        Presensi.mata_kuliah_id == kmk.mata_kuliah_id,
                        Presensi.kelas_id == kmk.kelas_id
                    )
                )
            else:
                return jsonify({
                    'message': 'Kelas mata kuliah tidak valid',
                    'presensi': [],
                    'total': 0
                }), 404
        
        # Apply other filters
        if mahasiswa_id:
            query = query.filter(Presensi.mahasiswa_id == mahasiswa_id)
        if kelas_id:
            query = query.filter(Presensi.kelas_id == kelas_id)
        if mata_kuliah_id:
            query = query.filter(Presensi.mata_kuliah_id == mata_kuliah_id)
        if pertemuan:
            query = query.filter(Presensi.pertemuan == pertemuan)
        if tanggal:
            try:
                tanggal_obj = datetime.strptime(tanggal, '%Y-%m-%d').date()
                query = query.filter(Presensi.tanggal == tanggal_obj)
            except ValueError:
                return jsonify({'message': 'Format tanggal tidak valid (YYYY-MM-DD)'}), 400
        if status_kehadiran:
            query = query.filter(Presensi.status_kehadiran == status_kehadiran)
        
        # 4. Execute query dengan limit dan order
        presensi_list = query.order_by(
            Presensi.tanggal.desc(), 
            Presensi.waktu_presensi.desc()
        ).limit(1000).all()  # Add limit untuk performa
        
        # 5. Format response dengan EFFICIENT data loading
        result = []
        
        # Bulk load related data untuk efisiensi
        mahasiswa_ids = list(set(p.mahasiswa_id for p in presensi_list))
        kelas_ids = list(set(p.kelas_id for p in presensi_list))
        mata_kuliah_ids_in_result = list(set(p.mata_kuliah_id for p in presensi_list))
        
        # Load all related data in bulk
        mahasiswa_dict = {}
        if mahasiswa_ids:
            mahasiswa_data = db.session.query(Mahasiswa).filter(Mahasiswa.id.in_(mahasiswa_ids)).all()
            mahasiswa_dict = {m.id: m for m in mahasiswa_data}
        
        kelas_dict = {}
        if kelas_ids:
            kelas_data = db.session.query(Kelas).filter(Kelas.id.in_(kelas_ids)).all()
            kelas_dict = {k.id: k for k in kelas_data}
        
        mata_kuliah_dict = {}
        if mata_kuliah_ids_in_result:
            mata_kuliah_data = db.session.query(MataKuliah).filter(MataKuliah.id.in_(mata_kuliah_ids_in_result)).all()
            mata_kuliah_dict = {mk.id: mk for mk in mata_kuliah_data}
        
        # 6. Build result dengan data yang sudah di-load
        for presensi in presensi_list:
            try:
                mahasiswa = mahasiswa_dict.get(presensi.mahasiswa_id)
                kelas = kelas_dict.get(presensi.kelas_id)
                mata_kuliah = mata_kuliah_dict.get(presensi.mata_kuliah_id)
                
                result.append({
                    'id': presensi.id,
                    'tanggal': presensi.tanggal.isoformat() if presensi.tanggal else None,
                    'hari': presensi.hari,
                    'jadwal': presensi.jadwal,
                    'pertemuan': presensi.pertemuan,
                    'status_kehadiran': presensi.status_kehadiran,
                    'status_presensi': presensi.status_presensi,
                    'waktu_presensi': presensi.waktu_presensi.isoformat() if presensi.waktu_presensi else None,
                    'mahasiswa': {
                        'id': mahasiswa.id if mahasiswa else None,
                        'nama': mahasiswa.nama if mahasiswa else 'N/A',
                        'npm': mahasiswa.npm if mahasiswa else 'N/A'
                    },
                    'kelas': {
                        'id': kelas.id if kelas else None,
                        'nama_kelas': kelas.nama_kelas if kelas else 'N/A',
                        'semester': kelas.semester if kelas else None,
                        'tahun_ajaran': kelas.tahun_ajaran if kelas else None
                    },
                    'mata_kuliah': {
                        'id': mata_kuliah.id if mata_kuliah else None,
                        'kode': mata_kuliah.kode if mata_kuliah else 'N/A',
                        'nama': mata_kuliah.nama if mata_kuliah else 'N/A',
                        'sks': mata_kuliah.sks if mata_kuliah else None,
                        'dosen_id': mata_kuliah.dosen_id if mata_kuliah else None
                    }
                })
            except Exception as format_error:
                logger.error(f"Error formatting presensi {presensi.id}: {format_error}")
                continue
        
        # EXPLICIT SESSION CLOSE - SANGAT PENTING!
        db.session.close()
        
        return jsonify({
            'message': 'Data presensi berhasil ditemukan',
            'presensi': result,
            'total': len(result),
            'debug_info': {
                'filters_applied': {
                    'mata_kuliah_kode': mata_kuliah_kode,
                    'kelas_mata_kuliah_id': kelas_mata_kuliah_id,
                    'kelas_id': kelas_id,
                    'mata_kuliah_id': mata_kuliah_id,
                    'tanggal': tanggal,
                    'pertemuan': pertemuan,
                    'status_kehadiran': status_kehadiran
                },
                'dosen_mata_kuliah_count': len(mata_kuliah_ids)
            }
        }), 200
        
    except Exception as e:
        # EXPLICIT ROLLBACK DAN CLOSE
        try:
            db.session.rollback()
            db.session.close()
        except:
            pass
            
        logger.error(f"Error in get_attendance_list: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        
        return jsonify({'message': f'Terjadi kesalahan: {str(e)}'}), 500

@attendance_bp.route('/create-session', methods=['POST'])
@token_required
def create_attendance_session(current_user):
    """Create attendance session for all students in a class"""
    try:
        data = request.get_json()
        
        # Validasi input
        required_fields = ['kelas_id', 'mata_kuliah_id', 'tanggal', 'hari', 'jadwal', 'pertemuan']
        for field in required_fields:
            if field not in data:
                return jsonify({'message': f'Field {field} wajib diisi'}), 400
        
        kelas_id = data['kelas_id']
        mata_kuliah_id = data['mata_kuliah_id']
        tanggal = data['tanggal']
        hari = data['hari']
        jadwal = data['jadwal']
        pertemuan = data['pertemuan']
        
        # Validasi enum values
        valid_hari = ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu']
        valid_pertemuan = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', '13', '14', '15', '16']
        
        if hari not in valid_hari:
            return jsonify({'message': f'Hari harus salah satu dari: {", ".join(valid_hari)}'}), 400
        
        if pertemuan not in valid_pertemuan:
            return jsonify({'message': f'Pertemuan harus salah satu dari: {", ".join(valid_pertemuan)}'}), 400
        
        # Validasi format jadwal (HH:MM-HH:MM)
        import re
        jadwal_pattern = r'^([0-1]?[0-9]|2[0-3]):[0-5][0-9]-([0-1]?[0-9]|2[0-3]):[0-5][0-9]$'
        if not re.match(jadwal_pattern, jadwal):
            return jsonify({'message': 'Format jadwal tidak valid. Gunakan format HH:MM-HH:MM (contoh: 07:30-09:30)'}), 400
        
        # Validasi jam mulai < jam selesai
        try:
            jam_mulai, jam_selesai = jadwal.split('-')
            jam_mulai_parts = jam_mulai.split(':')
            jam_selesai_parts = jam_selesai.split(':')
            
            mulai_minutes = int(jam_mulai_parts[0]) * 60 + int(jam_mulai_parts[1])
            selesai_minutes = int(jam_selesai_parts[0]) * 60 + int(jam_selesai_parts[1])
            
            if selesai_minutes <= mulai_minutes:
                return jsonify({'message': 'Jam selesai harus lebih besar dari jam mulai'}), 400
                
        except (ValueError, IndexError):
            return jsonify({'message': 'Format jadwal tidak valid'}), 400
        
        # Convert string tanggal ke date object
        try:
            tanggal_obj = datetime.strptime(tanggal, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'message': 'Format tanggal tidak valid (YYYY-MM-DD)'}), 400
        
        # Validasi tanggal tidak boleh masa lampau
        if tanggal_obj < date.today():
            return jsonify({'message': 'Tanggal pertemuan tidak boleh di masa lampau'}), 400
        
        # Validasi kelas dan mata kuliah exist
        kelas = Kelas.query.get(kelas_id)
        mata_kuliah = MataKuliah.query.get(mata_kuliah_id)
        
        if not kelas:
            return jsonify({'message': 'Kelas tidak ditemukan'}), 404
        if not mata_kuliah:
            return jsonify({'message': 'Mata kuliah tidak ditemukan'}), 404
        
        # Cek apakah session sudah ada untuk tanggal dan pertemuan yang sama
        existing_session = Presensi.query.filter_by(
            kelas_id=kelas_id,
            mata_kuliah_id=mata_kuliah_id,
            tanggal=tanggal_obj,
            pertemuan=pertemuan
        ).first()
        
        if existing_session:
            return jsonify({'message': f'Sesi presensi untuk mata kuliah dan kelas ini pada tanggal {tanggal} pertemuan ke-{pertemuan} sudah ada'}), 409
        
        # Get semua mahasiswa di kelas
        mahasiswa_kelas = db.session.query(MahasiswaKelas)\
            .filter(MahasiswaKelas.kelas_id == kelas_id)\
            .all()
        
        if not mahasiswa_kelas:
            return jsonify({'message': 'Tidak ada mahasiswa di kelas ini'}), 404
        
        # Create presensi record untuk setiap mahasiswa di kelas
        presensi_records = []
        for mk in mahasiswa_kelas:
            presensi = Presensi(
                mahasiswa_id=mk.mahasiswa_id,
                kelas_id=kelas_id,
                mata_kuliah_id=mata_kuliah_id,
                tanggal=tanggal_obj,
                hari=hari,
                jadwal=jadwal,
                pertemuan=pertemuan,  # Added pertemuan field
                status_kehadiran='Alpha',  # default status
                status_presensi='Not Present'  # default status
            )
            presensi_records.append(presensi)
        
        # Save semua record
        db.session.add_all(presensi_records)
        db.session.commit()
        
        return jsonify({
            'message': 'Sesi presensi berhasil dibuat',
            'data': {
                'kelas_id': kelas_id,
                'mata_kuliah_id': mata_kuliah_id,
                'tanggal': tanggal,
                'hari': hari,
                'jadwal': jadwal,
                'pertemuan': pertemuan,
                'total_mahasiswa': len(presensi_records)
            }
        }), 201
        
    except Exception as e:
        db.session.rollback()
        print(f"Error in create_attendance_session: {str(e)}")
        return jsonify({'message': f'Gagal membuat sesi presensi: {str(e)}'}), 500

@attendance_bp.route('/<int:presensi_id>', methods=['GET'])
@token_required
def get_attendance_detail(current_user, presensi_id):
    """Get specific attendance record detail"""
    try:
        presensi = Presensi.query.get(presensi_id)
        
        if not presensi:
            return jsonify({'message': 'Record presensi tidak ditemukan'}), 404
        
        return jsonify({
            'message': 'Detail presensi berhasil ditemukan',
            'data': {
                'id': presensi.id,
                'tanggal': presensi.tanggal.isoformat(),
                'hari': presensi.hari,
                'jadwal': presensi.jadwal,
                'status_kehadiran': presensi.status_kehadiran,
                'status_presensi': presensi.status_presensi,
                'waktu_presensi': presensi.waktu_presensi.isoformat() if presensi.waktu_presensi else None,
                'mahasiswa': {
                    'id': presensi.mahasiswa.id,
                    'nama': presensi.mahasiswa.nama,
                    'npm': presensi.mahasiswa.npm
                },
                'kelas': {
                    'id': presensi.kelas.id,
                    'nama_kelas': presensi.kelas.nama_kelas,
                    'semester': presensi.kelas.semester,
                    'tahun_ajaran': presensi.kelas.tahun_ajaran
                },
                'mata_kuliah': {
                    'id': presensi.mata_kuliah.id,
                    'kode': presensi.mata_kuliah.kode,
                    'nama': presensi.mata_kuliah.nama,
                    'sks': presensi.mata_kuliah.sks
                }
            }
        }), 200
        
    except Exception as e:
        print(f"Error in get_attendance_detail: {str(e)}")
        return jsonify({'message': f'Terjadi kesalahan: {str(e)}'}), 500

@attendance_bp.route('/<int:presensi_id>', methods=['DELETE'])
@token_required
def delete_attendance(current_user, presensi_id):
    """Delete attendance record"""
    try:
        presensi = Presensi.query.get(presensi_id)
        
        if not presensi:
            return jsonify({'message': 'Record presensi tidak ditemukan'}), 404
        
        db.session.delete(presensi)
        try:
            # database operations
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            raise e
        finally:
            db.session.close()
        
        return jsonify({'message': 'Record presensi berhasil dihapus'}), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"Error in delete_attendance: {str(e)}")
        return jsonify({'message': f'Gagal menghapus record presensi: {str(e)}'}), 500

@attendance_bp.route('/update/<int:presensi_id>', methods=['PUT'])
@token_required
def update_attendance_status(current_user, presensi_id):
    """Update attendance status (kehadiran)"""
    try:
        data = request.get_json()
        new_status = data.get('status_kehadiran')

        if not new_status:
            return jsonify({'message': 'status_kehadiran wajib diisi'}), 400

        valid_statuses = ['Hadir', 'Alpha', 'Izin', 'Sakit']
        if new_status not in valid_statuses:
            return jsonify({'message': f'Status tidak valid. Gunakan salah satu dari: {", ".join(valid_statuses)}'}), 400

        presensi = Presensi.query.get(presensi_id)

        if not presensi:
            return jsonify({'message': 'Record presensi tidak ditemukan'}), 404

        # Update status kehadiran
        presensi.status_kehadiran = new_status

        # Logika tambahan: sesuaikan status_presensi jika perlu
        if new_status == 'Hadir':
            presensi.status_presensi = 'Present'
            if not presensi.waktu_presensi: # Jika sebelumnya Alpha/Izin/Sakit
                presensi.waktu_presensi = datetime.now()
        else: # Jika Izin, Sakit, atau Alpha
            presensi.status_presensi = 'Not Present'
            presensi.waktu_presensi = None # Hapus waktu presensi jika statusnya bukan Hadir

        try:
            # database operations
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            raise e
        finally:
            db.session.close()

        return jsonify({
            'message': 'Status presensi berhasil diperbarui',
            'data': {
                'id': presensi.id,
                'status_kehadiran': presensi.status_kehadiran,
                'status_presensi': presensi.status_presensi
            }
        }), 200

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error in update_attendance_status: {str(e)}")
        return jsonify({'message': f'Gagal memperbarui status presensi: {str(e)}'}), 500
        
def get_memory_usage():
    """Get current memory usage percentage"""
    return psutil.virtual_memory().percent

def check_memory_and_cleanup():
    """Check memory usage and cleanup if necessary"""
    memory_usage = get_memory_usage()
    
    if memory_usage > 80:
        logger.info(f"Memory cleanup triggered - RAM: {memory_usage}%")
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

def get_attendance_camera_with_timeout(timeout=10):
    """Get camera instance with timeout for attendance"""
    global attendance_current_video, attendance_camera_initialized
    
    start_time = time.time()
    
    try:
        # Force cleanup of existing camera
        if attendance_current_video is not None:
            try:
                attendance_current_video.release()
                time.sleep(0.2)
            except:
                pass
            attendance_current_video = None
        
        # Force OpenCV to release all cameras
        cv2.destroyAllWindows()
        
        # Try camera configurations
        camera_configs = [
            (0, cv2.CAP_DSHOW),   # Most common on Windows
            (1, cv2.CAP_DSHOW),
            (0, cv2.CAP_ANY),     # Fallback
        ]
        
        for camera_index, backend in camera_configs:
            if time.time() - start_time > timeout:
                logger.warning("Attendance camera initialization timeout")
                break
                
            try:
                logger.info(f"Trying attendance camera {camera_index} with backend {backend}")
                
                video = cv2.VideoCapture(camera_index, backend)
                
                if not video.isOpened():
                    video.release()
                    continue
                
                # Set camera properties for better performance
                video.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                video.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                video.set(cv2.CAP_PROP_FPS, 15)
                video.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                
                # Test camera
                ret, frame = video.read()
                if ret and frame is not None and frame.size > 0:
                    attendance_current_video = video
                    attendance_camera_initialized = True
                    logger.info(f"Attendance camera {camera_index} initialized successfully")
                    return video
                
                video.release()
                
            except Exception as e:
                logger.error(f"Attendance camera {camera_index} failed: {e}")
                try:
                    video.release()
                except:
                    pass
        
        logger.error("No working attendance camera found")
        return None
        
    except Exception as e:
        logger.error(f"Error in get_attendance_camera_with_timeout: {e}")
        return None

def safe_attendance_capture_frame(video, max_attempts=2):
    """Safely capture frame for attendance with retry attempts"""
    for attempt in range(max_attempts):
        try:
            ret, frame = video.read()
            if ret and frame is not None and frame.size > 0:
                return ret, frame
            time.sleep(0.05)
        except Exception as e:
            logger.error(f"Attendance capture attempt {attempt + 1} failed: {e}")
            time.sleep(0.05)
    
    return False, None

def force_attendance_cleanup():
    """Force cleanup of attendance camera resources"""
    global attendance_current_video, attendance_camera_initialized
    
    logger.info("Starting attendance camera cleanup...")
    
    try:
        # Release camera
        if attendance_current_video is not None:
            attendance_current_video.release()
            attendance_current_video = None
            
        # Destroy OpenCV windows
        cv2.destroyAllWindows()
        
        # Clear GPU cache
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.synchronize()
            
        # Force garbage collection
        gc.collect()
        
        # Reset flags
        attendance_camera_initialized = False
        
        logger.info("Attendance camera cleanup completed")
        
    except Exception as e:
        logger.error(f"Error during attendance camera cleanup: {e}")

def safe_capture_frame(video, max_attempts=2):
    """Safely capture frame with retry attempts"""
    for attempt in range(max_attempts):
        try:
            ret, frame = video.read()
            if ret and frame is not None and frame.size > 0:
                return ret, frame
            time.sleep(0.05)
        except Exception as e:
            logger.error(f"Capture attempt {attempt + 1} failed: {e}")
            time.sleep(0.05)
    
    return False, None

def load_face_data():
    """Load face embeddings and names from pickle files"""
    try:
        if not os.path.exists('data/names.pkl') or not os.path.exists('data/faces.pkl'):
            logger.warning("Face data files not found")
            return [], np.array([])
        
        with open('data/names.pkl', 'rb') as f:
            names = pickle.load(f)
        
        with open('data/faces.pkl', 'rb') as f:
            faces = pickle.load(f)
        
        return names, faces
    except Exception as e:
        logger.error(f"Error loading face data: {e}")
        return [], np.array([])

def convert_to_json_serializable(obj):
    """Convert numpy/torch objects to JSON serializable format"""
    if isinstance(obj, dict):
        return {k: convert_to_json_serializable(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [convert_to_json_serializable(v) for v in obj]
    elif hasattr(obj, 'item'):  # numpy scalar
        return obj.item()
    elif hasattr(obj, 'tolist'):  # numpy array
        return obj.tolist()
    else:
        return obj
    
@attendance_bp.route('/camera-capture-frame', methods=['POST'])
@cross_origin()
def camera_capture_frame_attendance():
    """Capture frame dari kamera backend untuk absensi - ENHANCED MULTI-FACE RECOGNITION"""
    global face_app, attendance_current_video, attendance_camera_initialized
    
    try:
        # Check if camera is initialized
        with attendance_camera_lock:
            if not attendance_camera_initialized or attendance_current_video is None:
                logger.warning("Camera capture called but camera not initialized")
                return jsonify({
                    'success': False, 
                    'message': 'Kamera belum diaktifkan. Klik tombol "Aktifkan Kamera" terlebih dahulu.'
                }), 400
            
            # Check if camera is still accessible
            if not attendance_current_video.isOpened():
                logger.warning("Camera is not opened, attempting to reinitialize")
                # Try to reinitialize once
                attendance_current_video = get_attendance_camera_with_timeout(timeout=5)
                if attendance_current_video is None:
                    attendance_camera_initialized = False
                    return jsonify({
                        'success': False, 
                        'message': 'Kamera terputus. Silakan aktifkan kamera kembali.'
                    }), 500
            
            # Capture frame using improved method
            ret, frame = safe_capture_frame(attendance_current_video, max_attempts=3)
            
            if not ret or frame is None:
                logger.error("Failed to capture frame with improved method")
                # Try to reinitialize camera
                try:
                    attendance_current_video.release()
                except:
                    pass
                
                attendance_current_video = get_attendance_camera_with_timeout(timeout=3)
                if attendance_current_video is None:
                    attendance_camera_initialized = False
                    return jsonify({
                        'success': False, 
                        'message': 'Gagal mengambil gambar dari kamera. Kamera mungkin sedang digunakan aplikasi lain.'
                    }), 500
                
                # Try capture again with new camera instance
                ret, frame = safe_capture_frame(attendance_current_video, max_attempts=2)
                if not ret or frame is None:
                    return jsonify({
                        'success': False, 
                        'message': 'Gagal mengambil gambar dari kamera setelah reinisialisasi.'
                    }), 500

        # Get form data
        mata_kuliah_kode = request.form.get('mata_kuliah_kode')
        kelas_id = request.form.get('kelas_id')
        pertemuan = request.form.get('pertemuan')
        tanggal = request.form.get('tanggal')
        real_time = request.form.get('real_time', 'false').lower() == 'true'
        
        # Validasi parameter yang diperlukan
        if not mata_kuliah_kode or not tanggal or not kelas_id or not pertemuan:
            logger.warning(f"Missing parameters - mata_kuliah_kode: {mata_kuliah_kode}, kelas_id: {kelas_id}, pertemuan: {pertemuan}, tanggal: {tanggal}")
            
            try:
                # Resize and encode frame for display
                height, width = frame.shape[:2]
                if width > 640:
                    scale = 640 / width
                    new_width = 640
                    new_height = int(height * scale)
                    frame = cv2.resize(frame, (new_width, new_height))
                
                encode_param = [cv2.IMWRITE_JPEG_QUALITY, 70]
                _, buffer = cv2.imencode('.jpg', frame, encode_param)
                frame_base64 = base64.b64encode(buffer).decode('utf-8')
                
                return jsonify({
                    'success': True,
                    'faces_detected': 0,
                    'frame_base64': frame_base64,
                    'message': 'Parameter tidak lengkap (mata_kuliah_kode, kelas_id, pertemuan, atau tanggal), menampilkan preview kamera.',
                    'recognized_faces': [],
                    'can_proceed': False
                })
                
            except Exception as e:
                logger.error(f"Error encoding frame: {e}")
                return jsonify({
                    'success': False, 
                    'message': 'Gagal mengenkode gambar'
                }), 500
        
        # Convert and validate parameters
        try:
            kelas_id = int(kelas_id)
            pertemuan_int = int(pertemuan)
            if pertemuan_int < 1 or pertemuan_int > 16:
                raise ValueError("Pertemuan must be between 1-16")
            pertemuan = str(pertemuan_int)
        except (ValueError, TypeError):
            logger.error(f"Invalid parameter format: kelas_id={kelas_id}, pertemuan={pertemuan}")
            return jsonify({'success': False, 'message': 'Format parameter tidak valid'}), 400
        
        # Get date and subject info
        try:
            tanggal_obj = datetime.strptime(tanggal, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'success': False, 'message': 'Format tanggal tidak valid'}), 400
        
        hari_names = ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu']
        scheduled_hari = hari_names[tanggal_obj.weekday()]
        
        # Get mata kuliah and validate kelas
        mata_kuliah = MataKuliah.query.filter_by(kode=mata_kuliah_kode).first()
        if not mata_kuliah:
            return jsonify({'success': False, 'message': 'Mata kuliah tidak ditemukan'}), 404
        
        kelas_mata_kuliah = KelasMataKuliah.query.filter_by(
            mata_kuliah_id=mata_kuliah.id,
            kelas_id=kelas_id
        ).first()
        
        if not kelas_mata_kuliah:
            logger.error(f"Kelas {kelas_id} tidak ditemukan untuk mata kuliah {mata_kuliah_kode}")
            return jsonify({
                'success': False, 
                'message': f'Kelas dengan ID {kelas_id} tidak ditemukan untuk mata kuliah {mata_kuliah_kode}'
            }), 404
        
        # Initialize face recognition models
        if not init_face_recognition_models():
            return jsonify({'success': False, 'message': 'Face recognition models tidak dapat diinisialisasi'}), 500
        
        # Prepare frames for processing
        original_frame = frame.copy()
        height, width = frame.shape[:2]
        if width > 640:
            scale = 640 / width
            new_width = 640
            new_height = int(height * scale)
            processing_frame = cv2.resize(frame, (new_width, new_height))
        else:
            processing_frame = frame.copy()
            scale = 1.0
        
        # ===== MULTI-FACE DETECTION =====
        start_time = time.time()
        try:
            faces = face_app.get(processing_frame)
            process_time = time.time() - start_time
            
        except Exception as e:
            logger.error(f"Face detection error: {e}")
            # Return frame for UI with error
            display_frame = original_frame.copy()
            if display_frame.shape[1] > 640:
                display_frame = cv2.resize(display_frame, (640, int(display_frame.shape[0] * 640 / display_frame.shape[1])))
            
            encode_param = [cv2.IMWRITE_JPEG_QUALITY, 70]
            _, buffer = cv2.imencode('.jpg', display_frame, encode_param)
            frame_base64 = base64.b64encode(buffer).decode('utf-8')
            
            return jsonify({
                'success': True,
                'faces_detected': 0,
                'frame_base64': frame_base64,
                'message': 'Gagal mendeteksi wajah',
                'recognized_faces': [],
                'can_proceed': False
            })
        
        # Prepare display frame
        display_frame = original_frame.copy()
        if display_frame.shape[1] > 640:
            display_scale = 640 / display_frame.shape[1]
            display_frame = cv2.resize(display_frame, (640, int(display_frame.shape[0] * display_scale)))
        else:
            display_scale = 1.0
        
        # Check if no faces detected
        if len(faces) == 0:
            logger.info("No faces detected in frame")
            encode_param = [cv2.IMWRITE_JPEG_QUALITY, 70]
            _, buffer = cv2.imencode('.jpg', display_frame, encode_param)
            frame_base64 = base64.b64encode(buffer).decode('utf-8')
            
            return jsonify({
                'success': True,
                'faces_detected': 0,
                'frame_base64': frame_base64,
                'message': f'Tidak ada wajah yang terdeteksi. Total {len(faces)} wajah. Posisikan wajah di depan kamera.',
                'process_time': process_time,
                'recognized_faces': [],
                'can_proceed': False
            })
        
        # ===== GET ENROLLED STUDENTS AND EXISTING ATTENDANCE DATA =====
        logger.info(f"Detected {len(faces)} face(s) for batch processing")
        
        enrolled_students = Mahasiswa.query.join(
            MahasiswaKelas, Mahasiswa.id == MahasiswaKelas.mahasiswa_id
        ).join(
            KelasMataKuliah, MahasiswaKelas.kelas_id == KelasMataKuliah.kelas_id
        ).filter(
            KelasMataKuliah.mata_kuliah_id == mata_kuliah.id,
            KelasMataKuliah.kelas_id == kelas_id
        ).all()
        
        logger.info(f"Found {len(enrolled_students)} enrolled students for batch recognition")
        
        # Get existing attendance data untuk semua mahasiswa di kelas ini
        existing_attendance = {}
        attendance_records = Presensi.query.filter_by(
            mata_kuliah_id=mata_kuliah.id,
            kelas_id=kelas_id,
            tanggal=tanggal_obj,
            pertemuan=pertemuan
        ).all()
        
        for record in attendance_records:
            existing_attendance[record.mahasiswa_id] = record
        
        # Load face encodings
        try:
            if not os.path.exists('data/names.pkl') or not os.path.exists('data/faces.pkl'):
                logger.warning("Face recognition data files not found")
                encode_param = [cv2.IMWRITE_JPEG_QUALITY, 70]
                _, buffer = cv2.imencode('.jpg', display_frame, encode_param)
                frame_base64 = base64.b64encode(buffer).decode('utf-8')
                
                return jsonify({
                    'success': True,
                    'faces_detected': len(faces),
                    'frame_base64': frame_base64,
                    'recognized_faces': [],
                    'can_proceed': False,
                    'message': 'Data wajah tidak ditemukan. Pastikan sudah melakukan registrasi wajah.',
                    'process_time': process_time
                })
            
            with open('data/names.pkl', 'rb') as f:
                stored_names = pickle.load(f)
            with open('data/faces.pkl', 'rb') as f:
                stored_faces = pickle.load(f)
            
            if len(stored_names) == 0 or len(stored_faces) == 0:
                logger.warning("No face data found in pickle files")
                encode_param = [cv2.IMWRITE_JPEG_QUALITY, 70]
                _, buffer = cv2.imencode('.jpg', display_frame, encode_param)
                frame_base64 = base64.b64encode(buffer).decode('utf-8')
                
                return jsonify({
                    'success': True,
                    'faces_detected': len(faces),
                    'frame_base64': frame_base64,
                    'recognized_faces': [],
                    'can_proceed': False,
                    'message': 'Data wajah kosong. Pastikan sudah melakukan registrasi wajah.',
                    'process_time': process_time
                })
                
        except Exception as e:
            logger.error(f"Error loading face data: {e}")
            encode_param = [cv2.IMWRITE_JPEG_QUALITY, 70]
            _, buffer = cv2.imencode('.jpg', display_frame, encode_param)
            frame_base64 = base64.b64encode(buffer).decode('utf-8')
            
            return jsonify({
                'success': True,
                'faces_detected': len(faces),
                'frame_base64': frame_base64,
                'recognized_faces': [],
                'can_proceed': False,
                'message': 'Gagal memuat data wajah yang tersimpan.',
                'process_time': process_time
            })
        
        # ===== BATCH PROCESSING FOR ALL FACES WITH ATTENDANCE STATUS CHECK =====
        recognition_threshold = 0.6
        recognized_faces = []
        face_regions_data = []
        
        for face_idx, face in enumerate(faces):
            try:
                face_embedding = face.embedding
                
                # Scale bbox back to original frame size
                bbox = face.bbox.astype(int)
                if scale != 1.0:
                    bbox = (bbox / scale).astype(int)
                
                # Extract face region for anti-spoofing
                face_x1, face_y1, face_x2, face_y2 = bbox
                face_region = original_frame[face_y1:face_y2, face_x1:face_x2]
                
                # Find best match for this face
                best_student_name = None
                highest_similarity = 0.0
                
                for i, (stored_name, stored_embedding) in enumerate(zip(stored_names, stored_faces)):
                    try:
                        similarity = np.dot(face_embedding, stored_embedding) / (
                            np.linalg.norm(face_embedding) * np.linalg.norm(stored_embedding)
                        )
                        
                        if similarity > highest_similarity and similarity > recognition_threshold:
                            highest_similarity = similarity
                            best_student_name = stored_name
                            
                    except Exception as e:
                        logger.error(f"Error comparing with stored face {i}: {e}")
                        continue
                
                # Find matching enrolled student
                matched_student = None
                if best_student_name:
                    for student in enrolled_students:
                        if student.nama == best_student_name:
                            matched_student = student
                            break
                
                # ===== CHECK ATTENDANCE STATUS FIRST =====
                is_already_attended = False
                attendance_record = None
                
                if matched_student:
                    attendance_record = existing_attendance.get(matched_student.id)
                    is_already_attended = (attendance_record and 
                                         attendance_record.status_presensi == 'Present')
                
                # ===== CONDITIONAL LIVENESS DETECTION =====
                liveness_score = 0.0
                liveness_details = {}
                liveness_time = 0.0
                
                # HANYA lakukan liveness detection jika mahasiswa BELUM absen
                if matched_student and not is_already_attended:
                    liveness_start_time = time.time()
                    liveness_score, liveness_details = perform_liveness_detection(face_region, original_frame)
                    liveness_time = time.time() - liveness_start_time
                    logger.info(f"Liveness check for {matched_student.nama}: {liveness_score:.3f}")
                elif matched_student and is_already_attended:
                    # Skip liveness detection untuk yang sudah absen
                    liveness_score = 1.0  # Set to max since already attended
                    liveness_details = {'skipped': 'already_attended'}
                    liveness_time = 0.0
                    logger.info(f"Skipping liveness check for {matched_student.nama} - already attended")
                else:
                    # Unknown face, still do liveness check for security
                    liveness_start_time = time.time()
                    liveness_score, liveness_details = perform_liveness_detection(face_region, original_frame)
                    liveness_time = time.time() - liveness_start_time
                
                # Store face data for validation
                face_data = {
                    'face_idx': face_idx,
                    'face_region': face_region,
                    'bbox': bbox,
                    'embedding': face_embedding,
                    'motion_score': liveness_details.get('motion', 0),
                    'overall_score': liveness_score,
                    'liveness_details': liveness_details,
                    'liveness_time': liveness_time
                }
                face_regions_data.append(face_data)
                
                # Create recognition result for this face
                face_result = {
                    'face_index': face_idx,
                    'bbox': bbox.tolist(),
                    'similarity': float(highest_similarity),
                    'liveness_score': float(liveness_score),
                    'liveness_passed': liveness_score >= liveness_score_threshold or is_already_attended,
                    'liveness_details': convert_to_json_serializable(liveness_details),
                    'recognized': bool(matched_student),
                    'student': {
                        'id': matched_student.id,
                        'nama': matched_student.nama,
                        'npm': matched_student.npm
                    } if matched_student else None,
                    'attendance_recorded': False,
                    'already_attended': is_already_attended,
                    'message': '',
                    'detection_metrics': {
                        'liveness_detection_time_ms': round(liveness_time * 1000, 1),
                        'cosine_similarity_score': round(float(highest_similarity), 4),
                        'confidence_percentage': round(float(highest_similarity) * 100, 2),
                        'recognition_threshold': recognition_threshold,
                        'liveness_skipped': is_already_attended
                    }
                }
                
                # ===== PROCESS ATTENDANCE LOGIC =====
                if matched_student and is_already_attended:
                    # Already attended - no need for further processing
                    face_result['already_attended'] = True
                    face_result['message'] = f'{matched_student.nama} sudah melakukan presensi pertemuan {pertemuan}'
                    face_result['attendance_time'] = attendance_record.waktu_presensi.strftime('%H:%M:%S') if attendance_record.waktu_presensi else None
                    
                elif matched_student and liveness_score >= liveness_score_threshold and real_time:
                    # Student recognized, liveness passed, record attendance
                    try:
                        current_datetime = datetime.now()
                        current_time = current_datetime.time()
                        
                        jadwal = '07:30-09:30'  # Default
                        if current_time >= datetime.strptime('07:30', '%H:%M').time() and current_time < datetime.strptime('09:30', '%H:%M').time():
                            jadwal = '07:30-09:30'
                        elif current_time >= datetime.strptime('10:00', '%H:%M').time() and current_time < datetime.strptime('12:00', '%H:%M').time():
                            jadwal = '10:00-12:00'
                        elif current_time >= datetime.strptime('13:00', '%H:%M').time() and current_time < datetime.strptime('15:00', '%H:%M').time():
                            jadwal = '13:00-15:00'
                        elif current_time >= datetime.strptime('15:30', '%H:%M').time() and current_time < datetime.strptime('17:30', '%H:%M').time():
                            jadwal = '15:30-17:30'
                        
                        if attendance_record:
                            # Update existing record
                            attendance_record.status_presensi = 'Present'
                            attendance_record.status_kehadiran = 'Hadir'
                            attendance_record.waktu_presensi = current_datetime
                            attendance_record.hari = scheduled_hari
                            attendance_record.jadwal = jadwal
                        else:
                            # Create new record
                            new_attendance = Presensi(
                                mahasiswa_id=matched_student.id,
                                kelas_id=kelas_id,
                                mata_kuliah_id=mata_kuliah.id,
                                tanggal=tanggal_obj,
                                hari=scheduled_hari,
                                jadwal=jadwal,
                                pertemuan=pertemuan,
                                status_kehadiran='Hadir',
                                status_presensi='Present',
                                waktu_presensi=current_datetime
                            )
                            db.session.add(new_attendance)
                            existing_attendance[matched_student.id] = new_attendance
                        
                            try:
                                # database operations
                                db.session.commit()
                            except Exception as e:
                                db.session.rollback()
                                raise e
                            finally:
                                db.session.close()
                        
                        face_result['attendance_recorded'] = True
                        face_result['attendance_time'] = current_datetime.strftime('%H:%M:%S')
                        face_result['message'] = f'✅ Presensi berhasil dicatat untuk {matched_student.nama}'
                        
                        logger.info(f"Attendance recorded for {matched_student.nama} (face {face_idx+1})")
                        
                    except Exception as db_error:
                        db.session.rollback()
                        logger.error(f"Database error for face {face_idx}: {db_error}")
                        face_result['message'] = f'Gagal mencatat presensi untuk {matched_student.nama}: {str(db_error)}'
                        
                elif matched_student and liveness_score < liveness_score_threshold:
                    # Student recognized but anti-spoofing failed
                    face_result['message'] = f'Anti-spoofing gagal untuk {matched_student.nama}. Score: {liveness_score:.3f}'
                    
                elif matched_student and not real_time:
                    # Non-real-time mode
                    face_result['message'] = f'Mahasiswa {matched_student.nama} teridentifikasi untuk pertemuan {pertemuan}'
                    
                else:
                    # Face not recognized or not enrolled
                    if highest_similarity > 0:
                        face_result['message'] = f'Wajah terdeteksi (similarity: {highest_similarity:.2f}) tapi tidak dikenali atau tidak terdaftar di kelas ini'
                    else:
                        face_result['message'] = 'Wajah tidak dikenali'
                
                recognized_faces.append(face_result)
                
            except Exception as face_error:
                logger.error(f"Error processing face {face_idx}: {face_error}")
                recognized_faces.append({
                    'face_index': face_idx,
                    'error': str(face_error),
                    'message': f'Error memproses wajah {face_idx+1}'
                })
        
        # ===== DRAW BOUNDING BOXES FOR ALL FACES WITH NEW FORMAT =====
        for face_result in recognized_faces:
            if 'bbox' not in face_result:
                continue
                
            bbox = face_result['bbox']
            
            # Scale bbox for display frame
            if display_scale != 1.0:
                bbox_display = [int(coord * display_scale) for coord in bbox]
            else:
                bbox_display = bbox
            
            # Determine box color and text based on result
            if face_result.get('already_attended'):
                # BLUE for already attended - NEW FORMAT
                color = (255, 0, 0)  # Blue in BGR
                student = face_result.get('student')
                if student:
                    nama_text = student['nama']
                    npm_text = student['npm']
                    status_text = "SUDAH ABSEN"
                else:
                    nama_text = "Unknown"
                    npm_text = "N/A"
                    status_text = "SUDAH ABSEN"
                    
            elif face_result.get('attendance_recorded'):
                # GREEN for just recorded attendance
                color = (0, 255, 0)
                student = face_result.get('student')
                if student:
                    nama_text = student['nama']
                    npm_text = student['npm']
                    status_text = "✅ PRESENSI TERCATAT"
                else:
                    nama_text = "Unknown"
                    npm_text = "N/A"
                    status_text = "✅ PRESENSI TERCATAT"
                    
            elif face_result.get('recognized'):
                # For recognized but not yet attended - show liveness score
                if face_result.get('liveness_passed'):
                    color = (0, 255, 0)  # Green
                else:
                    color = (0, 0, 255)  # Red
                    
                student = face_result.get('student')
                if student:
                    nama_text = student['nama']
                    npm_text = student['npm']
                    liveness_score = face_result.get('liveness_score', 0)
                    status_text = f"Score: {liveness_score:.3f}"
                else:
                    nama_text = "Unknown"
                    npm_text = "N/A"
                    status_text = f"Score: {face_result.get('liveness_score', 0):.3f}"
                    
            else:
                # RED for unknown/unrecognized
                color = (0, 0, 255)
                nama_text = "Tidak Dikenali"
                npm_text = "N/A"
                similarity = face_result.get('similarity', 0)
                status_text = f"Sim: {similarity:.2f}"
            
            # Draw bounding box
            cv2.rectangle(display_frame, (bbox_display[0], bbox_display[1]), (bbox_display[2], bbox_display[3]), color, 2)
            
            # Calculate text positions with proper spacing
            text_y_start = bbox_display[1] - 10
            text_line_height = 15
            
            # Draw texts in the new format with better spacing
            # Line 1: Nama
            cv2.putText(display_frame, nama_text, 
                       (bbox_display[0], text_y_start - (text_line_height * 2)), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
            
            # Line 2: NPM
            cv2.putText(display_frame, npm_text, 
                       (bbox_display[0], text_y_start - text_line_height), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.4, color, 1)
            
            # Line 3: Status/Score
            cv2.putText(display_frame, status_text, 
                       (bbox_display[0], text_y_start), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.4, color, 1)
            
            # Draw face number in top-right corner of bbox
            face_num_text = f"#{face_result['face_index'] + 1}"
            text_size = cv2.getTextSize(face_num_text, cv2.FONT_HERSHEY_SIMPLEX, 0.4, 1)[0]
            cv2.putText(display_frame, face_num_text, 
                       (bbox_display[2] - text_size[0] - 5, bbox_display[1] + 15), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.4, color, 1)
        
        # Encode final frame
        encode_param = [cv2.IMWRITE_JPEG_QUALITY, 70]
        _, buffer = cv2.imencode('.jpg', display_frame, encode_param)
        frame_base64 = base64.b64encode(buffer).decode('utf-8')
        
        # ===== PREPARE RESPONSE =====
        total_faces = len(faces)
        recognized_count = sum(1 for face in recognized_faces if face.get('recognized', False))
        attendance_recorded_count = sum(1 for face in recognized_faces if face.get('attendance_recorded', False))
        already_attended_count = sum(1 for face in recognized_faces if face.get('already_attended', False))
        
        # Create summary message
        if total_faces == 0:
            summary_message = "Tidak ada wajah terdeteksi"
        elif attendance_recorded_count > 0:
            summary_message = f"✅ {attendance_recorded_count} presensi berhasil dicatat dari {total_faces} wajah"
        elif already_attended_count > 0:
            summary_message = f"ℹ️ {already_attended_count} mahasiswa sudah absen dari {total_faces} wajah"
        elif recognized_count > 0:
            summary_message = f"✓ {recognized_count} wajah dikenali dari {total_faces} wajah terdeteksi"
        else:
            summary_message = f"❌ {total_faces} wajah terdeteksi tapi tidak ada yang dikenali"
        
        # Calculate overall metrics
        total_detection_time = time.time() - start_time
        
        response_data = {
            'success': True,
            'faces_detected': total_faces,
            'frame_base64': frame_base64,
            'recognized_faces': recognized_faces,
            'can_proceed': recognized_count > 0,
            'message': summary_message,
            'batch_summary': {
                'total_faces_detected': total_faces,
                'faces_recognized': recognized_count,
                'attendance_recorded': attendance_recorded_count,
                'already_attended': already_attended_count,
                'anti_spoofing_failed': sum(1 for face in recognized_faces 
                                          if face.get('recognized') and not face.get('liveness_passed') and not face.get('already_attended'))
            },
            'process_time': process_time,
            'total_detection_time': total_detection_time,
            'pertemuan': pertemuan,
            'detection_metrics': {
                'total_detection_time_seconds': round(total_detection_time, 3),
                'face_detection_time_seconds': round(process_time, 3),
                'faces_processed': total_faces,
                'batch_processing': True,
                'average_similarity': round(sum(face.get('similarity', 0) for face in recognized_faces) / max(len(recognized_faces), 1), 4),
                'average_liveness_score': round(sum(face.get('liveness_score', 0) for face in recognized_faces) / max(len(recognized_faces), 1), 4),
                'liveness_checks_performed': sum(1 for face in recognized_faces if not face.get('already_attended', False)),
                'liveness_checks_skipped': sum(1 for face in recognized_faces if face.get('already_attended', False))
            }
        }
        
        logger.info(f"Batch processing completed: {total_faces} faces detected, {recognized_count} recognized, {attendance_recorded_count} attendance recorded, {already_attended_count} already attended")
        
        return jsonify(response_data)
        
    except Exception as e:
        # Ensure session is clean on any error
        try:
            db.session.rollback()
        except:
            pass
            
        logger.error(f"Error in camera_capture_frame_attendance: {e}")
        traceback.print_exc()
        return jsonify({
            'success': False, 
            'message': f'Terjadi kesalahan: {str(e)}'
        }), 500
                            
@attendance_bp.route('/camera-face-recognition', methods=['POST'])
@cross_origin()
def camera_face_recognition_attendance():
    """Face recognition untuk presensi menggunakan kamera backend"""
    try:
        # Get form data
        mata_kuliah_kode = request.form.get('mata_kuliah_kode')
        tanggal = request.form.get('tanggal')
        mahasiswa_id = request.form.get('mahasiswa_id')
        
        if not mata_kuliah_kode or not tanggal or not mahasiswa_id:
            return jsonify({'success': False, 'message': 'Mata kuliah kode, tanggal, dan mahasiswa ID wajib diisi'}), 400
        
        # Convert tanggal string ke date object
        try:
            tanggal_obj = datetime.strptime(tanggal, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'success': False, 'message': 'Format tanggal tidak valid'}), 400
        
        # Get mata kuliah info
        mata_kuliah = MataKuliah.query.filter_by(kode=mata_kuliah_kode).first()
        if not mata_kuliah:
            return jsonify({'success': False, 'message': 'Mata kuliah tidak ditemukan'}), 404
        
        # Get mahasiswa info
        mahasiswa = Mahasiswa.query.get(mahasiswa_id)
        if not mahasiswa:
            return jsonify({'success': False, 'message': 'Data mahasiswa tidak ditemukan'}), 404
        
        # Cari presensi record untuk mahasiswa ini pada tanggal dan mata kuliah yang dimaksud
        presensi = Presensi.query.filter_by(
            mahasiswa_id=mahasiswa.id,
            mata_kuliah_id=mata_kuliah.id,
            tanggal=tanggal_obj
        ).first()
        
        if not presensi:
            return jsonify({
                'success': False,
                'message': f'Sesi presensi untuk mata kuliah {mata_kuliah.nama} pada tanggal {tanggal} belum dibuat'
            }), 404
        
        # Cek apakah sudah absen
        if presensi.status_presensi == 'Present':
            return jsonify({
                'success': False,
                'message': f'{mahasiswa.nama} sudah melakukan presensi untuk mata kuliah ini',
                'mahasiswa': {
                    'id': mahasiswa.id,
                    'nama': mahasiswa.nama,
                    'npm': mahasiswa.npm
                },
                'waktu_presensi': presensi.updated_at.strftime('%H:%M:%S') if presensi.updated_at else None
            }), 409
        
        # Update status presensi
        presensi.status_kehadiran = 'Hadir'
        presensi.status_presensi = 'Present'
        presensi.updated_at = datetime.utcnow()
        
        # Commit changes
        try:
            # database operations
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            raise e
        finally:
            db.session.close()
        
        # Cleanup camera setelah absensi berhasil
        try:
            force_attendance_cleanup()
        except:
            pass
        
        return jsonify({
            'success': True,
            'message': f'Presensi berhasil untuk {mahasiswa.nama}',
            'mahasiswa': {
                'id': mahasiswa.id,
                'nama': mahasiswa.nama,
                'npm': mahasiswa.npm
            },
            'waktu_presensi': presensi.updated_at.strftime('%H:%M:%S'),
            'mata_kuliah': {
                'id': mata_kuliah.id,
                'nama': mata_kuliah.nama,
                'kode': mata_kuliah.kode
            }
        })
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error in camera_face_recognition_attendance: {e}")
        traceback.print_exc()
        return jsonify({
            'success': False, 
            'message': f'Terjadi kesalahan: {str(e)}'
        }), 500

@attendance_bp.route('/camera-stop', methods=['POST'])
@cross_origin()
def stop_attendance_camera():
    """Stop attendance camera dan release resources"""
    try:
        force_attendance_cleanup()
        return jsonify({'success': True, 'message': 'Kamera berhasil dihentikan'})
        
    except Exception as e:
        logger.error(f"Error stopping attendance camera: {e}")
        return jsonify({'success': False, 'message': f'Gagal menghentikan kamera: {str(e)}'}), 500

@attendance_bp.route('/camera-test', methods=['GET'])
@cross_origin()
def test_attendance_camera():
    """Test camera access untuk attendance"""
    try:
        # System info
        system_info = {
            "cuda_available": torch.cuda.is_available(),
            "gpu_count": torch.cuda.device_count() if torch.cuda.is_available() else 0,
            "memory_usage": get_memory_usage()
        }
        
        if torch.cuda.is_available():
            system_info["gpu_name"] = torch.cuda.get_device_name(0)
        
        # Quick camera test
        working_cameras = []
        for camera_index in range(2):
            try:
                video = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
                if video.isOpened():
                    ret, frame = video.read()
                    if ret and frame is not None:
                        working_cameras.append(camera_index)
                video.release()
            except:
                pass
        
        if working_cameras:
            return jsonify({
                'success': True,
                'message': f'Ditemukan {len(working_cameras)} kamera yang berfungsi',
                'working_cameras': working_cameras,
                'system_info': system_info
            })
        else:
            return jsonify({
                'success': False,
                'message': 'Tidak ditemukan kamera yang berfungsi',
                'system_info': system_info
            }), 500
            
    except Exception as e:
        logger.error(f"Attendance camera test error: {e}")
        return jsonify({
            'success': False,
            'message': f'Test kamera gagal: {str(e)}'
        }), 500

@attendance_bp.route('/camera-start', methods=['POST'])
@cross_origin()
def start_attendance_camera():
    """Initialize and start the camera for attendance with improved error handling."""
    global attendance_current_video, attendance_camera_initialized
    
    with attendance_camera_lock:
        if attendance_camera_initialized and attendance_current_video is not None:
            # Test if current camera is still working
            try:
                ret, frame = safe_capture_frame(attendance_current_video, max_attempts=1)
                if ret and frame is not None:
                    return jsonify({'success': True, 'message': 'Kamera sudah aktif.'})
                else:
                    # Camera is not working, reinitialize
                    logger.warning("Existing camera not working, reinitializing...")
                    force_attendance_cleanup()
            except:
                force_attendance_cleanup()
        
        force_attendance_cleanup()  # Ensure clean state before starting
        
        if not init_face_recognition_models():
            return jsonify({'success': False, 'message': 'Gagal menginisialisasi model pengenalan wajah'}), 500
        
        logger.info("Attempting to initialize camera...")
        
        # Use improved camera initialization
        attendance_current_video = get_attendance_camera_with_timeout(timeout=10)
        
        if attendance_current_video is not None:
            attendance_camera_initialized = True
            
            # Get camera info
            camera_info = {
                'width': int(attendance_current_video.get(cv2.CAP_PROP_FRAME_WIDTH)),
                'height': int(attendance_current_video.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                'fps': int(attendance_current_video.get(cv2.CAP_PROP_FPS))
            }
            
            logger.info("Camera successfully initialized for attendance")
            return jsonify({
                'success': True, 
                'message': 'Kamera berhasil diaktifkan',
                'camera_info': camera_info
            })
        else:
            logger.error("Failed to initialize camera for attendance")
            return jsonify({
                'success': False, 
                'message': 'Gagal mengaktifkan kamera. Pastikan kamera tidak digunakan aplikasi lain dan driver terinstall dengan benar.'
            }), 500