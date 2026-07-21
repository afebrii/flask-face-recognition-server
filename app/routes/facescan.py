from flask import Blueprint, request, jsonify
from flask_cors import cross_origin
from app.models.user_models import Mahasiswa, WajahMahasiswa
from app import db, socketio
import cv2
import numpy as np
import os
import pickle
import time
from ultralytics import YOLO
from insightface.app import FaceAnalysis
import base64
from datetime import datetime
import threading
import shutil
import traceback
import torch
import atexit
import gc
import psutil
import logging
import subprocess
from flask import url_for

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

face_scan_bp = Blueprint('face_scan', __name__)

# Initialize models globally with better management
yolo_model = None
face_app = None
camera_lock = threading.Lock()
current_video = None
camera_initialized = False
model_lock = threading.Lock()

# Memory management - DIKURANGI FREKUENSI CLEANUP
MAX_MEMORY_USAGE = 85  # Dinaikkan threshold
REQUEST_COUNTER = 0
CLEANUP_INTERVAL = 100  # Dikurangi frekuensi cleanup

def get_memory_usage():
    """Get current memory usage percentage"""
    return psutil.virtual_memory().percent

def get_gpu_memory():
    """Get GPU memory usage percentage - SIMPLIFIED"""
    try:
        if not torch.cuda.is_available():
            return 0
        
        device = torch.cuda.current_device()
        total_memory = torch.cuda.get_device_properties(device).total_memory
        allocated_memory = torch.cuda.memory_allocated(device)
        
        if total_memory > 0:
            usage_percent = (allocated_memory / total_memory) * 100
            return min(usage_percent, 100.0)
        
        return 0
        
    except Exception as e:
        logger.error(f"Error getting GPU memory: {e}")
        return 0

def get_gpu_memory_detailed():
    """Get detailed GPU memory information"""
    try:
        if not torch.cuda.is_available():
            return {
                "available": False,
                "total_mb": 0,
                "allocated_mb": 0,
                "cached_mb": 0,
                "free_mb": 0,
                "usage_percent": 0
            }
        
        device = torch.cuda.current_device()
        
        total_memory = torch.cuda.get_device_properties(device).total_memory
        allocated_memory = torch.cuda.memory_allocated(device)
        cached_memory = torch.cuda.memory_reserved(device)
        free_memory = total_memory - cached_memory
        
        total_mb = total_memory / (1024 * 1024)
        allocated_mb = allocated_memory / (1024 * 1024)
        cached_mb = cached_memory / (1024 * 1024)
        free_mb = free_memory / (1024 * 1024)
        
        usage_percent = (allocated_memory / total_memory) * 100 if total_memory > 0 else 0
        
        return {
            "available": True,
            "device_name": torch.cuda.get_device_name(device),
            "total_mb": round(total_mb, 2),
            "allocated_mb": round(allocated_mb, 2),
            "cached_mb": round(cached_mb, 2),
            "free_mb": round(free_mb, 2),
            "usage_percent": round(usage_percent, 2)
        }
        
    except Exception as e:
        logger.error(f"Error getting detailed GPU memory: {e}")
        return {
            "available": False,
            "error": str(e)
        }

def get_nvidia_smi_gpu_usage():
    try:
        result = subprocess.run([
            'nvidia-smi', 
            '--query-gpu=utilization.gpu,memory.used,memory.total', 
            '--format=csv,noheader,nounits'
        ], capture_output=True, text=True, timeout=5)
        
        if result.returncode == 0:
            lines = result.stdout.strip().split('\n')
            gpu_data = []
            
            for line in lines:
                parts = line.split(',')
                if len(parts) >= 3:
                    gpu_util = float(parts[0].strip())
                    mem_used = float(parts[1].strip())
                    mem_total = float(parts[2].strip())
                    mem_percent = (mem_used / mem_total) * 100 if mem_total > 0 else 0
                    
                    gpu_data.append({
                        "gpu_utilization": gpu_util,
                        "memory_used_mb": mem_used,
                        "memory_total_mb": mem_total,
                        "memory_percent": round(mem_percent, 2)
                    })
            
            return gpu_data
        
        return []
        
    except Exception as e:
        logger.error(f"Error getting nvidia-smi data: {e}")
        return []

def check_memory_and_cleanup():
    """OPTIMIZED: Cleanup less frequently and more efficiently"""
    global REQUEST_COUNTER
    
    REQUEST_COUNTER += 1
    
    # Only check memory every 20 requests instead of every request
    if REQUEST_COUNTER % 20 != 0:
        return
    
    memory_usage = get_memory_usage()
    gpu_memory = get_gpu_memory()
    
    # Log occasionally
    if REQUEST_COUNTER % 100 == 0:
        logger.info(f"Memory Status - RAM: {memory_usage}%, GPU: {gpu_memory}%")
    
    # Only cleanup if really necessary
    should_cleanup = (
        memory_usage > MAX_MEMORY_USAGE or 
        gpu_memory > 90 or  # Higher threshold for GPU
        REQUEST_COUNTER % CLEANUP_INTERVAL == 0
    )
    
    if should_cleanup:
        logger.info(f"Memory cleanup triggered - RAM: {memory_usage}%, GPU: {gpu_memory}%")
        
        if torch.cuda.is_available():
            try:
                torch.cuda.empty_cache()
                # Single garbage collection instead of multiple
                gc.collect()
                
            except Exception as e:
                logger.error(f"Error during GPU cleanup: {e}")
        
        if REQUEST_COUNTER >= CLEANUP_INTERVAL:
            REQUEST_COUNTER = 0

def force_cleanup():
    """OPTIMIZED: Simplified cleanup"""
    global current_video, camera_initialized
    
    logger.info("Force cleanup...")
    
    try:
        # Release camera
        if current_video is not None:
            current_video.release()
            current_video = None
            
        # Destroy OpenCV windows
        try:
            cv2.destroyAllWindows()
        except:
            pass
        
        # Simple GPU cleanup
        if torch.cuda.is_available():
            try:
                torch.cuda.empty_cache()
                gc.collect()
            except Exception as e:
                logger.error(f"Error during cleanup: {e}")
        
        camera_initialized = False
        logger.info("Force cleanup completed")
        
    except Exception as e:
        logger.error(f"Error during force cleanup: {e}")

# Additional function to properly initialize models with GPU monitoring
def init_models_with_monitoring():
    """Initialize models with proper GPU monitoring"""
    global yolo_model, face_app
    
    try:
        # Log initial GPU state
        initial_gpu_info = get_gpu_memory_detailed()
        logger.info(f"GPU state before model loading: {initial_gpu_info}")
        
        # Check if already initialized
        if yolo_model is not None and face_app is not None:
            logger.info("Models already initialized")
            return True
        
        # Clear GPU cache before loading
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            gc.collect()
        
        # Check for GPU availability
        device = 'cuda' if torch.cuda.is_available() else 'cpu'
        logger.info(f"Using device: {device}")
        
        # Initialize YOLO
        from ultralytics import YOLO
        model_path = 'app/routes/yolov11n-face.pt'
        if not os.path.exists(model_path):
            logger.error(f"Model file not found: {model_path}")
            return False
        
        yolo_model = YOLO(model_path)
        if torch.cuda.is_available():
            yolo_model.to('cuda')
            logger.info("YOLO model loaded on GPU")
            
            # Check GPU memory after YOLO loading
            yolo_gpu_info = get_gpu_memory_detailed()
            logger.info(f"GPU state after YOLO: {yolo_gpu_info}")
        
        # Initialize InsightFace
        from insightface.app import FaceAnalysis
        face_app = FaceAnalysis(name='buffalo_s')
        ctx_id = 0 if torch.cuda.is_available() else -1
        face_app.prepare(ctx_id=ctx_id, det_size=(320, 320))
        logger.info(f"InsightFace initialized with ctx_id: {ctx_id}")
        
        # Final GPU memory check
        final_gpu_info = get_gpu_memory_detailed()
        logger.info(f"Final GPU state after all models: {final_gpu_info}")
        
        return True
        
    except Exception as e:
        logger.error(f"Error initializing models: {e}")
        import traceback
        traceback.print_exc()
        return False

def cleanup_resources():
    """Clean up resources when application shuts down"""
    logger.info("Application shutdown cleanup...")
    force_cleanup()

# Register cleanup function
atexit.register(cleanup_resources)

def check_memory_and_cleanup():
    """Check memory usage and cleanup if necessary"""
    global REQUEST_COUNTER
    
    REQUEST_COUNTER += 1
    
    memory_usage = get_memory_usage()
    gpu_memory = get_gpu_memory()
    
    if (memory_usage > MAX_MEMORY_USAGE or 
        gpu_memory > MAX_MEMORY_USAGE or 
        REQUEST_COUNTER % CLEANUP_INTERVAL == 0):
        
        logger.info(f"Memory cleanup triggered - RAM: {memory_usage}%, GPU: {gpu_memory}%")
        
        # Force garbage collection
        gc.collect()
        
        # Clear GPU cache
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            
        REQUEST_COUNTER = 0

def init_models():
    """FIXED: Initialize models dengan GPU yang benar"""
    global yolo_model, face_app
    
    with model_lock:
        try:
            # Check if already initialized
            if yolo_model is not None and face_app is not None:
                logger.info("Models already initialized")
                return True
            
            device = 'cuda' if torch.cuda.is_available() else 'cpu'
            logger.info(f"Using device: {device}")
            
            # Check model file
            model_path = 'app/routes/yolov11n-face.pt'
            if not os.path.exists(model_path):
                logger.error(f"Model file not found: {model_path}")
                return False
                
            # Initialize YOLO
            try:
                yolo_model = YOLO(model_path)
                if torch.cuda.is_available():
                    yolo_model.to('cuda')
                logger.info("YOLO model loaded on GPU")
            except Exception as e:
                logger.error(f"Failed to initialize YOLO: {e}")
                return False
            
            # PERBAIKAN: Initialize InsightFace dengan GPU yang BENAR
            try:
                face_app = FaceAnalysis(name='buffalo_s')
                
                # PENTING: ctx_id untuk GPU harus 0, untuk CPU harus -1
                if torch.cuda.is_available():
                    ctx_id = 0  # GPU
                    logger.info("InsightFace akan menggunakan GPU")
                else:
                    ctx_id = -1  # CPU
                    logger.info("InsightFace akan menggunakan CPU")
                
                # PREPARE dengan context yang benar
                face_app.prepare(ctx_id=ctx_id, det_size=(320, 320))
                
                # VERIFIKASI GPU usage
                if torch.cuda.is_available():
                    # Test detection untuk memastikan GPU digunakan
                    test_frame = np.zeros((480, 640, 3), dtype=np.uint8)
                    try:
                        start_gpu = torch.cuda.memory_allocated()
                        _ = face_app.get(test_frame)
                        end_gpu = torch.cuda.memory_allocated()
                        
                        if end_gpu > start_gpu:
                            logger.info(f"✓ InsightFace menggunakan GPU - Memory used: {(end_gpu-start_gpu)/1024/1024:.2f}MB")
                        else:
                            logger.warning("⚠ InsightFace mungkin tidak menggunakan GPU")
                            
                    except Exception as e:
                        logger.error(f"GPU test failed: {e}")
                
                logger.info(f"InsightFace initialized with ctx_id: {ctx_id}")
                
            except Exception as e:
                logger.error(f"Failed to initialize InsightFace: {e}")
                yolo_model = None
                return False
            
            logger.info("Models initialized successfully")
            return True
            
        except Exception as e:
            logger.error(f"Error initializing models: {e}")
            yolo_model = None
            face_app = None
            return False
        
def get_camera_with_timeout(timeout=5):  # Reduced timeout
    """OPTIMIZED: Faster camera initialization"""
    global current_video, camera_initialized
    
    start_time = time.time()
    
    try:
        if current_video is not None:
            try:
                current_video.release()
                time.sleep(0.1)  # Reduced sleep time
            except:
                pass
            current_video = None
        
        cv2.destroyAllWindows()
        
        # Simplified camera configs - hanya yang paling umum
        camera_configs = [
            (0, cv2.CAP_DSHOW),
            (0, cv2.CAP_ANY),
        ]
        
        for camera_index, backend in camera_configs:
            if time.time() - start_time > timeout:
                logger.warning("Camera initialization timeout")
                break
                
            try:
                video = cv2.VideoCapture(camera_index, backend)
                
                if not video.isOpened():
                    video.release()
                    continue
                
                # Smaller resolution for better performance
                video.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                video.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                video.set(cv2.CAP_PROP_FPS, 30)
                video.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # Reduced buffer
                
                ret, frame = video.read()
                if ret and frame is not None and frame.size > 0:
                    current_video = video
                    camera_initialized = True
                    logger.info(f"Camera {camera_index} initialized successfully")
                    return video
                
                video.release()
                
            except Exception as e:
                logger.error(f"Camera {camera_index} failed: {e}")
                try:
                    video.release()
                except:
                    pass
        
        logger.error("No working camera found")
        return None
        
    except Exception as e:
        logger.error(f"Error in get_camera_with_timeout: {e}")
        return None

def safe_capture_frame(video, max_attempts=1):  # Reduced attempts
    """OPTIMIZED: Faster frame capture"""
    for attempt in range(max_attempts):
        try:
            ret, frame = video.read()
            if ret and frame is not None and frame.size > 0:
                return ret, frame
            time.sleep(0.01)  # Reduced sleep
        except Exception as e:
            logger.error(f"Capture attempt {attempt + 1} failed: {e}")
            time.sleep(0.01)
    
    return False, None

# Register cleanup function
atexit.register(force_cleanup)

@face_scan_bp.route('/init', methods=['POST', 'OPTIONS'])
@cross_origin()
def initialize_models():
    """OPTIMIZED: Faster model initialization for 25-photo capture"""
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'})
    
    try:
        initial_gpu_info = get_gpu_memory_detailed()
        initial_ram = get_memory_usage()
        
        logger.info(f"Initializing models for 25-photo capture - RAM: {initial_ram}%, GPU: {initial_gpu_info}")
        
        if init_models():
            final_gpu_info = get_gpu_memory_detailed()
            final_ram = get_memory_usage()
            
            return jsonify({
                "status": "success", 
                "message": "Models initialized successfully for 25-photo capture system",
                "capture_config": {
                    "total_photos": 25,
                    "poses": 5,
                    "photos_per_pose": 5,
                    "pose_names": ["Lurus ke Kamera", "Lihat ke Kiri", "Lihat ke Kanan", "Lihat ke Atas", "Lihat ke Bawah"]
                },
                "system_info": {
                    "ram_usage": final_ram,
                    "gpu_info": final_gpu_info,
                    "cuda_available": torch.cuda.is_available()
                }
            })
        else:
            return jsonify({"status": "error", "message": "Failed to initialize models"}), 500
            
    except Exception as e:
        logger.error(f"Error in initialize_models: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

@face_scan_bp.route('/capture-frame', methods=['POST', 'OPTIONS'])
@cross_origin()
def capture_frame():
    """OPTIMIZED: Lightweight face scanning like add_faces.py"""
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'})
    
    global yolo_model, face_app, current_video
    
    try:
        # Reduced memory checking frequency for performance
        if REQUEST_COUNTER % 20 == 0:
            check_memory_and_cleanup()
        
        # Check if models are initialized
        if face_app is None:
            logger.warning("Face analysis model not initialized")
            if not init_models():
                return jsonify({"status": "error", "message": "Models not initialized"}), 500
        
        data = request.json
        mahasiswa_id = data.get('mahasiswa_id')
        current_pose = data.get('current_pose', 0)
        is_scanning = data.get('is_scanning', False)
        realtime_mode = data.get('realtime_mode', False)
        
        if not mahasiswa_id:
            return jsonify({"status": "error", "message": "mahasiswa_id is required"}), 400
        
        # Cache mahasiswa data to avoid repeated DB queries
        if not hasattr(capture_frame, '_mahasiswa_cache'):
            capture_frame._mahasiswa_cache = {}
        
        if mahasiswa_id not in capture_frame._mahasiswa_cache:
            mahasiswa = Mahasiswa.query.get(mahasiswa_id)
            if not mahasiswa:
                return jsonify({"status": "error", "message": "Student not found"}), 404
            capture_frame._mahasiswa_cache[mahasiswa_id] = mahasiswa
        else:
            mahasiswa = capture_frame._mahasiswa_cache[mahasiswa_id]
        
        # Thread-safe camera access
        with camera_lock:
            if current_video is None or not current_video.isOpened():
                current_video = get_camera_with_timeout(timeout=2)
                if current_video is None:
                    return jsonify({"status": "error", "message": "Cannot access camera"}), 500
            
            ret, frame = safe_capture_frame(current_video)
            
            if not ret or frame is None:
                logger.warning("Failed to capture frame, attempting reconnection")
                try:
                    current_video.release()
                    time.sleep(0.05)  # Reduced delay
                except:
                    pass
                current_video = get_camera_with_timeout(timeout=1)
                if current_video is None:
                    return jsonify({"status": "error", "message": "Camera unavailable"}), 500
                
                ret, frame = safe_capture_frame(current_video)
                if not ret or frame is None:
                    return jsonify({"status": "error", "message": "Failed to capture frame"}), 500
        
        # OPTIMIZATION 1: Minimal frame processing like add_faces.py
        frame_height, frame_width = frame.shape[:2]
        
        # Only resize if absolutely necessary and keep size reasonable
        if realtime_mode and frame_width > 640:
            scale = 640 / frame_width
            new_width = 640
            new_height = int(frame_height * scale)
            frame = cv2.resize(frame, (new_width, new_height))
        elif is_scanning and frame_width > 640:
            # Keep same size for scanning to match add_faces.py approach
            scale = 640 / frame_width
            new_width = 640
            new_height = int(frame_height * scale)
            frame = cv2.resize(frame, (new_width, new_height))
        
        # OPTIMIZATION 2: Simplified face detection (like add_faces.py)
        start_time = time.time()
        largest_face = None
        face_bbox = None
        
        try:
            # Use InsightFace with same config as add_faces.py
            faces_insight = face_app.get(frame)
            process_time = time.time() - start_time
            
            if len(faces_insight) > 0:
                # Take first face (like add_faces.py does)
                largest_face = faces_insight[0]
                face_bbox = largest_face.bbox.astype(int)
                
                # OPTIMIZATION 3: Minimal visual feedback to reduce processing
                if is_scanning:
                    # Simple green box like add_faces.py
                    cv2.rectangle(frame, (face_bbox[0], face_bbox[1]), (face_bbox[2], face_bbox[3]), (0, 255, 0), 2)
                    
                    # Minimal text overlay
                    pose_names = ["Lurus ke Kamera", "Lihat ke Kiri", "Lihat ke Kanan", "Lihat ke Atas", "Lihat ke Bawah"]
                    current_pose_name = pose_names[current_pose] if current_pose < len(pose_names) else "Unknown"
                    cv2.putText(frame, current_pose_name, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
                    cv2.putText(frame, f"{face_bbox[2] - face_bbox[0]}x{face_bbox[3] - face_bbox[1]}", 
                               (face_bbox[0], face_bbox[1]-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
                else:
                    # Minimal preview overlay
                    cv2.rectangle(frame, (face_bbox[0], face_bbox[1]), (face_bbox[2], face_bbox[3]), (0, 255, 0), 2)
                    cv2.putText(frame, "Live Preview", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                
        except Exception as e:
            logger.error(f"Face detection error: {e}")
            process_time = time.time() - start_time
        
        # OPTIMIZATION 4: Reduced JPEG quality and encoding optimization
        if realtime_mode:
            jpeg_quality = 50  # Lower quality for realtime
        elif is_scanning:
            jpeg_quality = 70  # Moderate quality for scanning
        else:
            jpeg_quality = 60  # Medium quality for preview
            
        # Use faster encoding parameters
        encode_params = [
            cv2.IMWRITE_JPEG_QUALITY, jpeg_quality,
            cv2.IMWRITE_JPEG_OPTIMIZE, 1,
            cv2.IMWRITE_JPEG_PROGRESSIVE, 0
        ]
        _, buffer = cv2.imencode('.jpg', frame, encode_params)
        frame_base64 = base64.b64encode(buffer).decode('utf-8')
        
        # OPTIMIZATION 5: Simplified response logic (like add_faces.py approach)
        if is_scanning and largest_face is not None:
            # SCANNING MODE: Save image and embedding with minimal validation
            try:
                embedding = largest_face.embedding
                confidence = float(largest_face.det_score) if hasattr(largest_face, 'det_score') else 1.0
                
                # Simple size-based quality check (like add_faces.py)
                face_width = face_bbox[2] - face_bbox[0]
                face_height = face_bbox[3] - face_bbox[1]
                face_area = face_width * face_height
                frame_area = frame.shape[0] * frame.shape[1]
                area_ratio = face_area / frame_area
                
                # More permissive threshold like add_faces.py
                if area_ratio > 0.02:  # Face should be at least 2% of frame
                    # OPTIMIZATION 6: Optional image saving (only if needed)
                    image_path = None
                    if data.get('save_images', False):  # Only save if explicitly requested
                        upload_dir = f"uploads/faces/{mahasiswa.npm}"
                        os.makedirs(upload_dir, exist_ok=True)
                        timestamp = int(time.time() * 1000)
                        image_filename = f"pose_{current_pose}_{timestamp}.jpg"
                        image_path = os.path.join(upload_dir, image_filename)
                        cv2.imwrite(image_path, frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                    
                    return jsonify({
                        "status": "success",
                        "face_detected": True,
                        "embedding": embedding.tolist(),
                        "bbox": face_bbox.tolist(),
                        "image_path": image_path,
                        "frame_base64": frame_base64,
                        "confidence": confidence,
                        "face_area_ratio": area_ratio,
                        "current_pose": current_pose,
                        "process_time": process_time,
                        "mode": "scanning_success"
                    })
                else:
                    # Face too small
                    return jsonify({
                        "status": "success",
                        "face_detected": True,
                        "frame_base64": frame_base64,
                        "face_area_ratio": area_ratio,
                        "message": f"Face too small. Move closer to camera.",
                        "current_pose": current_pose,
                        "mode": "scanning_small_face"
                    })
                    
            except Exception as e:
                logger.error(f"Error processing face for scanning: {e}")
                return jsonify({
                    "status": "success",
                    "face_detected": True,
                    "frame_base64": frame_base64,
                    "message": f"Face detected but processing failed: {str(e)}",
                    "current_pose": current_pose,
                    "mode": "scanning_error"
                })
        
        elif is_scanning and largest_face is None:
            # SCANNING MODE: No face detected
            return jsonify({
                "status": "success",
                "face_detected": False,
                "frame_base64": frame_base64,
                "message": "No face detected. Please position your face in the camera.",
                "current_pose": current_pose,
                "mode": "scanning_no_face"
            })
        
        else:
            # PREVIEW MODE: Minimal response
            return jsonify({
                "status": "success",
                "face_detected": largest_face is not None,
                "frame_base64": frame_base64,
                "bbox": face_bbox.tolist() if face_bbox is not None else None,
                "confidence": float(largest_face.det_score) if largest_face and hasattr(largest_face, 'det_score') else None,
                "message": "Live preview mode",
                "process_time": process_time,
                "mode": "preview"
            })
            
    except Exception as e:
        logger.error(f"Error in capture_frame: {e}")
        return jsonify({"status": "error", "message": f"Internal error: {str(e)}"}), 500

@face_scan_bp.route('/save-embeddings', methods=['POST', 'OPTIONS'])
@cross_origin()
def save_embeddings():
    """ENHANCED: Save 25 embeddings from 5 poses to database and pickle files"""
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'})
    
    try:
        data = request.json
        mahasiswa_id = data.get('mahasiswa_id')
        embeddings = data.get('embeddings', [])
        
        logger.info(f"Saving embeddings for mahasiswa_id: {mahasiswa_id}")
        logger.info(f"Number of embeddings received: {len(embeddings)}")
        
        if not mahasiswa_id:
            return jsonify({"status": "error", "message": "mahasiswa_id is required"}), 400
            
        if not embeddings:
            return jsonify({"status": "error", "message": "No embeddings provided"}), 400
        
        # Validate embedding count (should be exactly 25 for complete scan)
        if len(embeddings) != 25:
            logger.warning(f"Expected 25 embeddings, got {len(embeddings)}")
            if len(embeddings) > 25:
                embeddings = embeddings[:25]  # Trim to 25
                logger.info("Trimmed embeddings to 25")
            else:
                logger.info(f"Proceeding with {len(embeddings)} embeddings (incomplete scan)")
        
        mahasiswa = Mahasiswa.query.get(mahasiswa_id)
        if not mahasiswa:
            return jsonify({"status": "error", "message": "Student not found"}), 404
        
        os.makedirs('data', exist_ok=True)
        
        embeddings_array = np.array(embeddings)
        
        # Load existing data
        names = []
        faces = np.array([])
        
        try:
            if os.path.exists('data/names.pkl'):
                with open('data/names.pkl', 'rb') as f:
                    names = pickle.load(f)
            
            if os.path.exists('data/faces.pkl'):
                with open('data/faces.pkl', 'rb') as f:
                    faces = pickle.load(f)
        except Exception as e:
            logger.error(f"Error loading existing data: {e}")
            names = []
            faces = np.array([])
        
        # Remove existing data for this student
        if names:
            indices_to_remove = [i for i, name in enumerate(names) if name == mahasiswa.nama]
            if indices_to_remove:
                logger.info(f"Removing {len(indices_to_remove)} existing embeddings for {mahasiswa.nama}")
                names = [name for i, name in enumerate(names) if i not in indices_to_remove]
                if faces.size > 0:
                    faces = np.delete(faces, indices_to_remove, axis=0)
        
        # Add new data (all 25 embeddings with same name)
        new_names = [mahasiswa.nama] * len(embeddings)
        names.extend(new_names)
        
        if faces.size == 0:
            faces = embeddings_array
        else:
            faces = np.vstack([faces, embeddings_array])
        
        # Save data with backup
        try:
            # Create backup of existing files
            if os.path.exists('data/names.pkl'):
                shutil.copy2('data/names.pkl', 'data/names_backup.pkl')
            if os.path.exists('data/faces.pkl'):
                shutil.copy2('data/faces.pkl', 'data/faces_backup.pkl')
            
            # Save new data
            with open('data/names.pkl', 'wb') as f:
                pickle.dump(names, f)
            
            with open('data/faces.pkl', 'wb') as f:
                pickle.dump(faces, f)
            
            logger.info(f"Successfully saved pickle files with {len(faces)} total embeddings")
            
        except Exception as e:
            logger.error(f"Error saving pickle files: {e}")
            # Restore backup if save failed
            try:
                if os.path.exists('data/names_backup.pkl'):
                    shutil.copy2('data/names_backup.pkl', 'data/names.pkl')
                if os.path.exists('data/faces_backup.pkl'):
                    shutil.copy2('data/faces_backup.pkl', 'data/faces.pkl')
            except:
                pass
            return jsonify({"status": "error", "message": f"Failed to save embeddings: {str(e)}"}), 500
        
        # Database operations
        try:
            existing_record = WajahMahasiswa.query.filter_by(mahasiswa_id=mahasiswa_id).first()
            if existing_record:
                old_path = existing_record.foto_path
                if os.path.exists(old_path):
                    try:
                        # Archive old photos instead of deleting
                        archive_path = f"{old_path}_archived_{int(time.time())}"
                        shutil.move(old_path, archive_path)
                        logger.info(f"Archived old photos to {archive_path}")
                    except Exception as e:
                        logger.error(f"Error archiving old photos: {e}")
                
                db.session.delete(existing_record)
            
            wajah_record = WajahMahasiswa(
                mahasiswa_id=mahasiswa_id,
                foto_path=f"uploads/faces/{mahasiswa.npm}",
                created_at=datetime.utcnow()
            )
            db.session.add(wajah_record)
            db.session.flush()
            
            mahasiswa.selected_wajah_id = wajah_record.id
            
            db.session.commit()
            logger.info(f"Database updated successfully for {mahasiswa.nama}")
            
        except Exception as e:
            db.session.rollback()
            logger.error(f"Database error: {e}")
            return jsonify({"status": "error", "message": f"Database error: {str(e)}"}), 500
        
        # Count photos and analyze by pose
        photo_count = 0
        photos_by_pose = {i: 0 for i in range(5)}
        photo_dir = f"uploads/faces/{mahasiswa.npm}"
        
        if os.path.exists(photo_dir):
            photo_files = [f for f in os.listdir(photo_dir) if f.lower().endswith(('.jpg', '.jpeg', '.png'))]
            photo_count = len(photo_files)
            
            # Analyze photos by pose
            for filename in photo_files:
                try:
                    if 'pose_' in filename:
                        pose_num = int(filename.split('pose_')[1].split('_')[0])
                        if 0 <= pose_num < 5:
                            photos_by_pose[pose_num] += 1
                except:
                    pass
        
        return jsonify({
            "status": "success",
            "message": f"Successfully saved {len(embeddings)} embeddings for {mahasiswa.nama}",
            "embeddings_saved": len(embeddings),
            "photos_saved": photo_count,
            "photos_by_pose": photos_by_pose,
            "total_embeddings_in_system": len(faces),
            "total_people_in_system": len(set(names)),
            "database_id": wajah_record.id,
            "scan_complete": len(embeddings) == 25,
            "poses_captured": len([p for p in photos_by_pose.values() if p > 0])
        })
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error in save_embeddings: {e}")
        return jsonify({"status": "error", "message": f"Internal error: {str(e)}"}), 500
    
@face_scan_bp.route('/stop-capture', methods=['POST', 'OPTIONS'])
@cross_origin()
def stop_capture():
    """Stop camera capture and release resources"""
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'})
    
    try:
        force_cleanup()
        return jsonify({"status": "success", "message": "Camera stopped and resources cleaned"})
        
    except Exception as e:
        logger.error(f"Error stopping capture: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

@face_scan_bp.route('/camera-test', methods=['GET', 'OPTIONS'])
@cross_origin()
def test_camera():
    """Test camera access with system info"""
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'})
    
    try:
        gpu_info = get_gpu_memory_detailed()
        nvidia_info = get_nvidia_smi_gpu_usage()
        
        system_info = {
            "cuda_available": torch.cuda.is_available(),
            "gpu_count": torch.cuda.device_count() if torch.cuda.is_available() else 0,
            "memory_usage": get_memory_usage(),
            "gpu_memory_torch": gpu_info,
            "gpu_memory_nvidia": nvidia_info[0] if nvidia_info else None
        }
        
        # Quick camera test
        working_cameras = []
        for camera_index in range(2):
            try:
                video = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
                if video.isOpened():
                    ret, frame = video.read()
                    if ret and frame is not None:
                        working_cameras.append({
                            "index": camera_index,
                            "resolution": f"{frame.shape[1]}x{frame.shape[0]}" if frame is not None else "unknown"
                        })
                video.release()
            except:
                pass
        
        if working_cameras:
            return jsonify({
                "status": "success",
                "message": f"Found {len(working_cameras)} working camera(s)",
                "working_cameras": working_cameras,
                "system_info": system_info
            })
        else:
            return jsonify({
                "status": "error",
                "message": "No working cameras found",
                "system_info": system_info
            }), 500
            
    except Exception as e:
        logger.error(f"Camera test error: {e}")
        return jsonify({
            "status": "error",
            "message": f"Camera test failed: {str(e)}"
        }), 500

@face_scan_bp.route('/system-status', methods=['GET', 'OPTIONS'])
@cross_origin()
def get_system_status():
    """Get detailed system status with accurate GPU monitoring"""
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'})
    
    try:
        # Get detailed GPU info
        gpu_info = get_gpu_memory_detailed()
        nvidia_info = get_nvidia_smi_gpu_usage()
        
        status = {
            "models_initialized": yolo_model is not None and face_app is not None,
            "camera_initialized": camera_initialized,
            "memory_usage": get_memory_usage(),
            "gpu_info_torch": gpu_info,
            "gpu_info_nvidia": nvidia_info[0] if nvidia_info else None,
            "request_count": REQUEST_COUNTER,
            "total_embeddings": 0,
            "total_people": 0,
            "cuda_available": torch.cuda.is_available(),
            "torch_version": torch.__version__ if hasattr(torch, '__version__') else 'unknown'
        }
        
        # Count embeddings
        try:
            if os.path.exists('data/names.pkl'):
                with open('data/names.pkl', 'rb') as f:
                    names = pickle.load(f)
                    status["total_embeddings"] = len(names)
                    status["total_people"] = len(set(names))
        except Exception as e:
            logger.error(f"Error reading data files: {e}")
        
        return jsonify({"status": "success", "data": status})
        
    except Exception as e:
        logger.error(f"System status error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

@face_scan_bp.route('/face-data/<int:mahasiswa_id>', methods=['GET', 'OPTIONS'])
@cross_origin()
def get_face_data(mahasiswa_id):
    """Get face data for a specific student"""
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'})
    
    try:
        mahasiswa = Mahasiswa.query.get(mahasiswa_id)
        if not mahasiswa:
            return jsonify({"status": "error", "message": "Mahasiswa tidak ditemukan"}), 404
        
        wajah_record = WajahMahasiswa.query.filter_by(mahasiswa_id=mahasiswa_id).first()
        
        if not wajah_record:
            return jsonify({
                "status": "success",
                "message": "Face data not found",
                "data": None
            })
        
        # Count photos
        foto_dir = wajah_record.foto_path
        total_photos = 0
        photo_files = []
        
        if os.path.exists(foto_dir):
            try:
                files = os.listdir(foto_dir)
                photo_files = [f for f in files if f.lower().endswith(('.jpg', '.jpeg', '.png'))]
                total_photos = len(photo_files)
            except Exception as e:
                logger.error(f"Error counting photos: {e}")
        
        return jsonify({
            "status": "success",
            "data": {
                "id": wajah_record.id,
                "mahasiswa_id": mahasiswa_id,
                "total_photos": total_photos,
                "created_at": wajah_record.created_at.isoformat() if wajah_record.created_at else None
            }
        })
        
    except Exception as e:
        logger.error(f"Error in get_face_data: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

@face_scan_bp.route('/photos/<int:mahasiswa_id>', methods=['GET', 'OPTIONS'])
@cross_origin()
def get_scanned_photos(mahasiswa_id):
    """Get a list of photo URLs for a specific student."""
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'})

    try:
        # PERBAIKAN: Ambil data mahasiswa untuk mendapatkan NPM
        from app.models.user_models import Mahasiswa
        mahasiswa = Mahasiswa.query.get(mahasiswa_id)
        
        if not mahasiswa:
            return jsonify({
                "status": "error",
                "message": "Mahasiswa tidak ditemukan",
                "photos": []
            })
        
        # Ambil NPM mahasiswa
        npm_mahasiswa = mahasiswa.npm
        logger.info(f"Processing photos for mahasiswa_id: {mahasiswa_id}, NPM: {npm_mahasiswa}")

        # Cari record WajahMahasiswa yang berisi path ke folder foto
        wajah_record = WajahMahasiswa.query.filter_by(mahasiswa_id=mahasiswa_id).first()

        if not wajah_record:
            return jsonify({
                "status": "success",
                "message": "Data wajah tidak ditemukan untuk mahasiswa ini.",
                "photos": []
            })

        foto_dir = wajah_record.foto_path
        logger.info(f"Original foto_path from database: {foto_dir}")
        
        # PERBAIKAN: Cari direktori foto yang sebenarnya ada
        # Prioritaskan mencari berdasarkan NPM terlebih dahulu
        possible_foto_dirs = []
        
        # Jika foto_dir dari database
        if foto_dir:
            possible_foto_dirs.append(foto_dir)
        
        # Coba beberapa kemungkinan lokasi berdasarkan NPM (bukan ID)
        from flask import current_app
        app_root = current_app.root_path
        
        # Kemungkinan 1: server/app/uploads/faces/NPM
        possible_foto_dirs.append(os.path.join(app_root, 'uploads', 'faces', str(npm_mahasiswa)))
        
        # Kemungkinan 2: server/uploads/faces/NPM  
        possible_foto_dirs.append(os.path.join(os.path.dirname(app_root), 'uploads', 'faces', str(npm_mahasiswa)))
        
        # Kemungkinan 3: server/uploads/faces/NPM (menggunakan .. untuk naik satu level)
        possible_foto_dirs.append(os.path.join(app_root, '..', 'uploads', 'faces', str(npm_mahasiswa)))
        
        # Kemungkinan 4: Fallback dengan mahasiswa_id (untuk backward compatibility)
        possible_foto_dirs.append(os.path.join(app_root, 'uploads', 'faces', str(mahasiswa_id)))
        possible_foto_dirs.append(os.path.join(os.path.dirname(app_root), 'uploads', 'faces', str(mahasiswa_id)))
        
        # Cari direktori yang benar-benar ada
        actual_foto_dir = None
        used_identifier = None  # Track apakah menggunakan NPM atau ID
        
        for test_dir in possible_foto_dirs:
            normalized_dir = os.path.normpath(test_dir)
            logger.info(f"Checking directory: {normalized_dir}")
            if os.path.exists(normalized_dir):
                actual_foto_dir = normalized_dir
                # Tentukan identifier yang digunakan dari path
                if str(npm_mahasiswa) in normalized_dir:
                    used_identifier = str(npm_mahasiswa)
                else:
                    used_identifier = str(mahasiswa_id)
                logger.info(f"Found photo directory at: {actual_foto_dir} using identifier: {used_identifier}")
                break
        
        # Periksa apakah direktori foto ada di server
        if not actual_foto_dir:
            logger.error(f"Photo directory not found. Tried paths: {possible_foto_dirs}")
            return jsonify({
                "status": "success",
                "message": f"Direktori foto tidak ditemukan untuk mahasiswa NPM: {npm_mahasiswa}",
                "photos": [],
                "debug_info": {
                    "mahasiswa_id": mahasiswa_id,
                    "npm": npm_mahasiswa,
                    "database_path": foto_dir,
                    "tried_paths": possible_foto_dirs,
                    "app_root": app_root
                }
            })
        
        photo_files = []
        # Ambil semua file gambar dari direktori
        try:
            files = os.listdir(actual_foto_dir)
            photo_files = sorted([f for f in files if f.lower().endswith(('.jpg', '.jpeg', '.png'))])
            logger.info(f"Found {len(photo_files)} photo files in {actual_foto_dir}")
        except Exception as e:
            logger.error(f"Error reading photo directory {actual_foto_dir}: {e}")
            return jsonify({"status": "error", "message": f"Gagal membaca direktori foto: {str(e)}"}), 500

        # PERBAIKAN: Buat URL menggunakan identifier yang benar (NPM atau ID yang ditemukan)
        photo_urls = []
        for filename in photo_files:
            try:
                # Gunakan route dengan identifier yang sesuai dengan struktur folder
                url = url_for('serve_face_photo', student_id=used_identifier, filename=filename, _external=True)
                logger.info(f"Generated URL for {filename}: {url}")
            except Exception as e:
                # Fallback manual URL construction
                url = f"{request.url_root.rstrip('/')}/uploads/faces/{used_identifier}/{filename}"
                logger.warning(f"Using fallback URL for {filename}: {url}")
            
            photo_urls.append({
                "url": url,
                "filename": filename
            })

        return jsonify({
            "status": "success",
            "photos": photo_urls,
            "total_photos": len(photo_urls),
            "debug_info": {
                "mahasiswa_id": mahasiswa_id,
                "npm": npm_mahasiswa,
                "found_directory": actual_foto_dir,
                "used_identifier": used_identifier,
                "database_path": foto_dir
            }
        })

    except Exception as e:
        logger.error(f"Error in get_scanned_photos: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"status": "error", "message": f"Internal error: {str(e)}"}), 500

@face_scan_bp.route('/delete-face-data/<int:mahasiswa_id>', methods=['DELETE', 'OPTIONS'])
@cross_origin()
def delete_face_data(mahasiswa_id):
    """Delete all face data for a student: DB record, photos, and pickle embeddings."""
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'})

    try:
        # 1. Dapatkan data mahasiswa
        mahasiswa = Mahasiswa.query.get(mahasiswa_id)
        if not mahasiswa:
            return jsonify({"status": "error", "message": "Mahasiswa tidak ditemukan"}), 404

        logger.info(f"Starting deletion process for mahasiswa: {mahasiswa.nama} (ID: {mahasiswa.id})")

        # 2. Hapus dari Database dan dapatkan path foto
        foto_path_to_delete = None
        try:
            wajah_record = WajahMahasiswa.query.filter_by(mahasiswa_id=mahasiswa_id).first()
            if wajah_record:
                foto_path_to_delete = wajah_record.foto_path
                logger.info(f"Found DB record. Photo path to delete: {foto_path_to_delete}")
                db.session.delete(wajah_record)
            
            # Reset foreign key di tabel mahasiswa
            mahasiswa.selected_wajah_id = None
            db.session.commit()
            logger.info("Database record deleted and mahasiswa record updated successfully.")
        except Exception as e:
            db.session.rollback()
            logger.error(f"Database deletion failed: {e}")
            return jsonify({"status": "error", "message": f"Gagal menghapus data dari database: {str(e)}"}), 500

        # 3. Hapus Folder Foto dari File Sistem
        if foto_path_to_delete and os.path.exists(foto_path_to_delete):
            try:
                shutil.rmtree(foto_path_to_delete)
                logger.info(f"Successfully deleted photo directory: {foto_path_to_delete}")
            except Exception as e:
                logger.error(f"Failed to delete photo directory {foto_path_to_delete}: {e}")
                # Lanjutkan proses meskipun folder gagal dihapus, tapi log error
        else:
            logger.warning(f"Photo directory not found or path was null, skipping filesystem deletion.")

        # 4. Hapus Embedding dari File Pickle (names.pkl & faces.pkl)
        try:
            # Pastikan file ada sebelum diproses
            if not os.path.exists('data/names.pkl') or not os.path.exists('data/faces.pkl'):
                 logger.warning("Pickle files not found, skipping embedding deletion.")
            else:
                with open('data/names.pkl', 'rb') as f_names:
                    names_list = pickle.load(f_names)
                with open('data/faces.pkl', 'rb') as f_faces:
                    faces_list = pickle.load(f_faces)

                logger.info(f"Loaded {len(names_list)} names and {len(faces_list)} faces from pickle files.")

                # Buat list baru yang tidak mengandung data mahasiswa yang dihapus
                indices_to_keep = [i for i, name in enumerate(names_list) if name != mahasiswa.nama]
                
                if len(indices_to_keep) < len(names_list):
                    new_names = [names_list[i] for i in indices_to_keep]
                    new_faces = faces_list[indices_to_keep]

                    # Simpan kembali file pickle yang sudah bersih
                    with open('data/names.pkl', 'wb') as f_names:
                        pickle.dump(new_names, f_names)
                    with open('data/faces.pkl', 'wb') as f_faces:
                        pickle.dump(new_faces, f_faces)

                    logger.info(f"Removed {len(names_list) - len(new_names)} embeddings. New total: {len(new_names)}.")
                else:
                    logger.info("No embeddings found for this student in pickle files.")

        except Exception as e:
            logger.error(f"Failed to update pickle files: {e}")
            # Ini adalah error kritis, mungkin perlu intervensi manual
            return jsonify({"status": "error", "message": f"Gagal memperbarui file embedding: {str(e)}"}), 500

        return jsonify({"status": "success", "message": f"Semua data wajah untuk {mahasiswa.nama} telah berhasil dihapus."})

    except Exception as e:
        logger.error(f"Unhandled error in delete_face_data: {e}")
        traceback.print_exc()
        return jsonify({"status": "error", "message": f"Terjadi kesalahan internal: {str(e)}"}), 500