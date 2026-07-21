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

# Global variables untuk camera management
attendance_camera_lock = threading.Lock()
attendance_current_video = None
attendance_camera_initialized = False
face_app = None

# --- TAMBAHAN BARU: Variabel untuk FPS ---
fps_start_time = 0
fps_frame_count = 0
# -----------------------------------------

attendance_bp = Blueprint('presensi', __name__)

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Global variables untuk camera management (tambahkan di bagian global variables)
attendance_camera_lock = threading.Lock()
attendance_current_video = None
attendance_camera_initialized = False
face_app = None

attendance_bp = Blueprint('presensi', __name__)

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
    """Get attendance list with optional filters"""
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
        
        # Start with a base query on the Presensi table
        query = Presensi.query
        mata_kuliah_joined = False
        
        # PENTING: Filter berdasarkan dosen yang sedang login
        # Hanya tampilkan presensi untuk mata kuliah yang diajar oleh dosen ini
        if hasattr(current_user, 'dosen_id'):  # Jika current_user adalah dosen
            dosen_id = current_user.dosen_id if hasattr(current_user, 'dosen_id') else current_user.id
            query = query.join(MataKuliah, Presensi.mata_kuliah_id == MataKuliah.id)
            query = query.filter(MataKuliah.dosen_id == dosen_id)
            mata_kuliah_joined = True
        elif hasattr(current_user, 'role') and current_user.role == 'dosen':
            # Alternative: jika current_user memiliki role dosen dan id langsung merujuk ke dosen
            query = query.join(MataKuliah, Presensi.mata_kuliah_id == MataKuliah.id)
            query = query.filter(MataKuliah.dosen_id == current_user.id)
            mata_kuliah_joined = True
        else:
            # Jika bukan dosen, kembalikan error atau empty result
            return jsonify({
                'message': 'Akses ditolak: Hanya dosen yang dapat melihat data presensi',
                'presensi': [],
                'total': 0
            }), 403
        
        # Handle filtering by mata_kuliah_kode (kode mata kuliah)
        if mata_kuliah_kode:
            # Jika belum join MataKuliah, lakukan join
            if not mata_kuliah_joined:
                query = query.join(MataKuliah, Presensi.mata_kuliah_id == MataKuliah.id)
                mata_kuliah_joined = True
            query = query.filter(MataKuliah.kode == mata_kuliah_kode)
        
        # Handle filtering by kelas_mata_kuliah_id
        if kelas_mata_kuliah_id:
            # Join dengan KelasMataKuliah untuk mendapatkan relasi yang tepat
            query = query.join(KelasMataKuliah, 
                             db.and_(
                                 KelasMataKuliah.mata_kuliah_id == Presensi.mata_kuliah_id,
                                 KelasMataKuliah.kelas_id == Presensi.kelas_id
                             )).filter(KelasMataKuliah.id == kelas_mata_kuliah_id)
        
        # Apply other filters one by one if they are provided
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
        
        # Execute the final query with EXPLICIT joins to get related data
        try:
            # Pastikan join dengan MataKuliah jika belum di-join
            if not mata_kuliah_joined:
                query = query.join(MataKuliah, Presensi.mata_kuliah_id == MataKuliah.id)
            
            # JOIN EKSPLISIT dengan kondisi yang jelas
            presensi_list = query\
                .join(Mahasiswa, Presensi.mahasiswa_id == Mahasiswa.id)\
                .join(Kelas, Presensi.kelas_id == Kelas.id)\
                .order_by(Presensi.tanggal.desc(), Presensi.waktu_presensi.desc()).all()
                
        except Exception as join_error:
            # Fallback jika ada masalah dengan join
            print(f"Join error: {join_error}")
            try:
                # Coba dengan join step by step yang lebih eksplisit
                if not mata_kuliah_joined:
                    query = query.join(MataKuliah, Presensi.mata_kuliah_id == MataKuliah.id)
                
                # Join satu per satu dengan kondisi eksplisit
                query = query.join(Mahasiswa, Presensi.mahasiswa_id == Mahasiswa.id)
                query = query.join(Kelas, Presensi.kelas_id == Kelas.id)
                presensi_list = query.order_by(Presensi.tanggal.desc(), Presensi.waktu_presensi.desc()).all()
                
            except Exception as fallback_error:
                print(f"Fallback error: {fallback_error}")
                
                # Last resort: query dengan subquery untuk menghindari join kompleks
                try:
                    # Get mata kuliah IDs untuk dosen ini
                    dosen_id = current_user.dosen_id if hasattr(current_user, 'dosen_id') else current_user.id
                    mata_kuliah_ids = db.session.query(MataKuliah.id).filter(
                        MataKuliah.dosen_id == dosen_id
                    ).subquery()
                    
                    # Query presensi tanpa join kompleks
                    base_query = Presensi.query.filter(
                        Presensi.mata_kuliah_id.in_(
                            db.session.query(mata_kuliah_ids.c.id)
                        )
                    )
                    
                    # Apply filters
                    if mata_kuliah_kode:
                        mk = MataKuliah.query.filter_by(kode=mata_kuliah_kode).first()
                        if mk:
                            base_query = base_query.filter(Presensi.mata_kuliah_id == mk.id)
                    
                    if kelas_mata_kuliah_id:
                        kmk = KelasMataKuliah.query.get(kelas_mata_kuliah_id)
                        if kmk:
                            base_query = base_query.filter(
                                db.and_(
                                    Presensi.mata_kuliah_id == kmk.mata_kuliah_id,
                                    Presensi.kelas_id == kmk.kelas_id
                                )
                            )
                    
                    if mahasiswa_id:
                        base_query = base_query.filter(Presensi.mahasiswa_id == mahasiswa_id)
                    if kelas_id:
                        base_query = base_query.filter(Presensi.kelas_id == kelas_id)
                    if mata_kuliah_id:
                        base_query = base_query.filter(Presensi.mata_kuliah_id == mata_kuliah_id)
                    if pertemuan:
                        base_query = base_query.filter(Presensi.pertemuan == pertemuan)
                    if tanggal:
                        try:
                            tanggal_obj = datetime.strptime(tanggal, '%Y-%m-%d').date()
                            base_query = base_query.filter(Presensi.tanggal == tanggal_obj)
                        except ValueError:
                            pass
                    if status_kehadiran:
                        base_query = base_query.filter(Presensi.status_kehadiran == status_kehadiran)
                    
                    presensi_list = base_query.order_by(
                        Presensi.tanggal.desc(), 
                        Presensi.waktu_presensi.desc()
                    ).all()
                    
                except Exception as final_error:
                    print(f"Final fallback error: {final_error}")
                    return jsonify({'message': f'Terjadi kesalahan dalam query database: {str(final_error)}'}), 500
        
        # Format the response to be sent back as JSON
        result = []
        for presensi in presensi_list:
            try:
                # Manually load relationships - PERBAIKAN: gunakan get() untuk safety
                mahasiswa = None
                kelas = None
                mata_kuliah = None
                
                try:
                    mahasiswa = db.session.get(Mahasiswa, presensi.mahasiswa_id)
                except:
                    mahasiswa = db.session.query(Mahasiswa).filter(Mahasiswa.id == presensi.mahasiswa_id).first()
                
                try:
                    kelas = db.session.get(Kelas, presensi.kelas_id)
                except:
                    kelas = db.session.query(Kelas).filter(Kelas.id == presensi.kelas_id).first()
                
                try:
                    mata_kuliah = db.session.get(MataKuliah, presensi.mata_kuliah_id)
                except:
                    mata_kuliah = db.session.query(MataKuliah).filter(MataKuliah.id == presensi.mata_kuliah_id).first()
                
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
                print(f"Error formatting presensi {presensi.id}: {format_error}")
                continue
        
        # Return the final JSON response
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
                }
            }
        }), 200
        
    except Exception as e:
        print(f"Error in get_attendance_list: {str(e)}")
        import traceback
        print(f"Traceback: {traceback.format_exc()}")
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
        db.session.commit()
        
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

        db.session.commit()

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

@attendance_bp.route('/camera-capture-frame', methods=['POST'])
@cross_origin()
def camera_capture_frame_attendance():
    """Capture frame dari kamera backend untuk absensi - MULTI FACE DETECTION"""
    global face_app, attendance_current_video, attendance_camera_initialized
    
    system_start_time = time.time()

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
        
        # Convert kelas_id to integer
        try:
            kelas_id = int(kelas_id)
        except (ValueError, TypeError):
            logger.error(f"Invalid kelas_id format: {kelas_id}")
            return jsonify({'success': False, 'message': 'Format kelas_id tidak valid'}), 400
        
        # Validate pertemuan (must be 1-16)
        try:
            pertemuan_int = int(pertemuan)
            if pertemuan_int < 1 or pertemuan_int > 16:
                raise ValueError("Pertemuan must be between 1-16")
            pertemuan = str(pertemuan_int)
        except (ValueError, TypeError):
            logger.error(f"Invalid pertemuan format: {pertemuan}")
            return jsonify({'success': False, 'message': 'Format pertemuan tidak valid (harus 1-16)'}, 400)
        
        # Get the correct date for this pertemuan
        try:
            tanggal_obj = datetime.strptime(tanggal, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'success': False, 'message': 'Format tanggal tidak valid'}), 400
        
        # Determine the correct day name from the scheduled date
        hari_names = ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu']
        scheduled_hari = hari_names[tanggal_obj.weekday()]
        
        # Get mata kuliah info
        mata_kuliah = MataKuliah.query.filter_by(kode=mata_kuliah_kode).first()
        if not mata_kuliah:
            return jsonify({'success': False, 'message': 'Mata kuliah tidak ditemukan'}), 404
        
        # Validasi kelas exists untuk mata kuliah ini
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
        
        # Initialize face recognition models jika belum
        if not init_face_recognition_models():
            return jsonify({'success': False, 'message': 'Face recognition models tidak dapat diinisialisasi'}), 500
        
        # Resize frame for faster processing
        original_frame = frame.copy()
        height, width = frame.shape[:2]
        if width > 640:
            scale = 640 / width
            new_width = 640
            new_height = int(height * scale)
            processing_frame = cv2.resize(frame, (new_width, new_height))
        else:
            processing_frame = frame.copy()
        
        # Face detection - START TIMING
        face_detection_start = time.time()
        try:
            faces = face_app.get(processing_frame)
            face_detection_time = time.time() - face_detection_start
            
        except Exception as e:
            logger.error(f"Face detection error: {e}")
            # Still return frame for UI
            try:
                height, width = original_frame.shape[:2]
                if width > 640:
                    scale = 640 / width
                    new_width = 640
                    new_height = int(height * scale)
                    display_frame = cv2.resize(original_frame, (new_width, new_height))
                else:
                    display_frame = original_frame.copy()
                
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
            except:
                return jsonify({
                    'success': False, 
                    'message': 'Gagal memproses gambar'
                }), 500
        
        # Prepare display frame (use original size for better quality)
        display_frame = original_frame.copy()
        
        # Check if no faces detected
        if len(faces) == 0:
            logger.info("No faces detected in frame")
            
            try:
                height, width = display_frame.shape[:2]
                if width > 640:
                    scale = 640 / width
                    new_width = 640
                    new_height = int(height * scale)
                    display_frame = cv2.resize(display_frame, (new_width, new_height))
                    
                encode_param = [cv2.IMWRITE_JPEG_QUALITY, 70]
                _, buffer = cv2.imencode('.jpg', display_frame, encode_param)
                frame_base64 = base64.b64encode(buffer).decode('utf-8')
                
            except Exception as e:
                logger.error(f"Error encoding frame: {e}")
                return jsonify({
                    'success': False, 
                    'message': 'Gagal mengenkode gambar'
                }), 500
            
            return jsonify({
                'success': True,
                'faces_detected': 0,
                'frame_base64': frame_base64,
                'message': 'Tidak ada wajah yang terdeteksi. Posisikan wajah Anda di depan kamera.',
                'process_time': face_detection_time,
                'recognized_faces': [],
                'can_proceed': False
            })
        
        # MULTI-FACE RECOGNITION LOGIC
        logger.info(f"Detected {len(faces)} face(s)")
        
        # Get enrolled students for this mata kuliah dan kelas spesifik
        enrolled_students = Mahasiswa.query.join(
            MahasiswaKelas, Mahasiswa.id == MahasiswaKelas.mahasiswa_id
        ).join(
            KelasMataKuliah, MahasiswaKelas.kelas_id == KelasMataKuliah.kelas_id
        ).filter(
            KelasMataKuliah.mata_kuliah_id == mata_kuliah.id,
            KelasMataKuliah.kelas_id == kelas_id
        ).all()
        
        logger.info(f"Found {len(enrolled_students)} enrolled students in class {kelas_id} for subject {mata_kuliah_kode}")
        
        # Load face encodings from pickle files
        try:
            if not os.path.exists('data/names.pkl') or not os.path.exists('data/faces.pkl'):
                logger.warning("Face recognition data files not found")
                # Still encode and return frame
                height, width = display_frame.shape[:2]
                if width > 640:
                    scale = 640 / width
                    new_width = 640
                    new_height = int(height * scale)
                    display_frame = cv2.resize(display_frame, (new_width, new_height))
                    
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
                    'process_time': face_detection_time
                })
            
            with open('data/names.pkl', 'rb') as f:
                stored_names = pickle.load(f)
            
            with open('data/faces.pkl', 'rb') as f:
                stored_faces = pickle.load(f)
            
            if len(stored_names) == 0 or len(stored_faces) == 0:
                logger.warning("No face data found in pickle files")
                # Still encode and return frame
                height, width = display_frame.shape[:2]
                if width > 640:
                    scale = 640 / width
                    new_width = 640
                    new_height = int(height * scale)
                    display_frame = cv2.resize(display_frame, (new_width, new_height))
                    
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
                    'process_time': face_detection_time
                })
                
        except Exception as e:
            logger.error(f"Error loading face data: {e}")
            # Still encode and return frame
            height, width = display_frame.shape[:2]
            if width > 640:
                scale = 640 / width
                new_width = 640
                new_height = int(height * scale)
                display_frame = cv2.resize(display_frame, (new_width, new_height))
                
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
                'process_time': face_detection_time
            })
        
        # Process all detected faces
        recognized_faces = []
        recognition_threshold = 0.6
        successful_attendances = []
        
        # Scale factor for bbox coordinates
        scale_back = 1.0
        if width > 640:
            scale_back = width / 640
            
        scale_display = 1.0
        if display_frame.shape[1] != original_frame.shape[1]:
            scale_display = display_frame.shape[1] / original_frame.shape[1]
        
        # START RECOGNITION TIMING
        recognition_start_time = time.time()
        
        for face_idx, face in enumerate(faces):
            # Individual face recognition timing
            individual_recognition_start = time.time()
            
            face_embedding = face.embedding
            
            # Scale bbox back to original frame size if needed
            bbox = face.bbox.astype(int)
            if width > 640:
                bbox = (bbox * scale_back).astype(int)
            
            # Scale bbox for display frame
            bbox_display = bbox.copy()
            if display_frame.shape[1] != original_frame.shape[1]:
                bbox_display = (bbox_display * scale_display).astype(int)
            
            # Find best match for this face
            best_student_name = None
            highest_similarity = 0.0
            best_student = None
            
            # Compare with stored faces
            for i, (stored_name, stored_embedding) in enumerate(zip(stored_names, stored_faces)):
                try:
                    # Calculate similarity using cosine similarity
                    similarity = np.dot(face_embedding, stored_embedding) / (
                        np.linalg.norm(face_embedding) * np.linalg.norm(stored_embedding)
                    )
                    
                    if similarity > highest_similarity and similarity > recognition_threshold:
                        highest_similarity = similarity
                        best_student_name = stored_name
                        
                except Exception as e:
                    logger.error(f"Error comparing with stored face {i}: {e}")
                    continue
            
            # Calculate individual recognition time
            individual_recognition_time = time.time() - individual_recognition_start
            
            # Find the matching student from enrolled students
            if best_student_name:
                for student in enrolled_students:
                    if student.nama == best_student_name:
                        best_student = student
                        break
                
                # If not found in enrolled students, log warning
                if not best_student:
                    logger.warning(f"Student {best_student_name} recognized but not enrolled in class {kelas_id} for subject {mata_kuliah_kode}")
            
            # Create face result object - UPDATED: Add detection_time
            face_result = {
                'bbox': {
                    'x1': int(bbox_display[0]),
                    'y1': int(bbox_display[1]),
                    'x2': int(bbox_display[2]),
                    'y2': int(bbox_display[3])
                },
                'similarity': float(highest_similarity),
                'detection_time': round(individual_recognition_time, 3),  # NEW: Add detection time in seconds
                'recognized': False,
                'student': None,
                'attendance_status': None,
                'already_attended': False,
                'attendance_recorded': False,
                'message': 'Wajah tidak dikenali atau tidak terdaftar'
            }
            
            if best_student:
                face_result['recognized'] = True
                # Convert SQLAlchemy object to dict to avoid JSON serialization error
                face_result['student'] = {
                    'id': best_student.id,
                    'nama': best_student.nama,
                    'npm': best_student.npm
                }
                
                try:
                    # Check existing attendance record for this specific pertemuan AND date
                    existing_attendance = Presensi.query.filter_by(
                        mahasiswa_id=best_student.id,
                        mata_kuliah_id=mata_kuliah.id,
                        kelas_id=kelas_id,
                        tanggal=tanggal_obj,
                        pertemuan=pertemuan
                    ).first()
                    
                    # If already marked as Present for this pertemuan
                    if existing_attendance and existing_attendance.status_presensi == 'Present':
                        face_result['already_attended'] = True
                        face_result['attendance_status'] = 'already_present'
                        face_result['message'] = f'Sudah absen pertemuan {pertemuan}'
                        if existing_attendance.waktu_presensi:
                            face_result['attendance_time'] = existing_attendance.waktu_presensi.strftime('%H:%M:%S')
                        
                        # Draw BLUE bounding box for already attended
                        cv2.rectangle(display_frame, 
                                    (bbox_display[0], bbox_display[1]), 
                                    (bbox_display[2], bbox_display[3]), 
                                    (255, 0, 0), 3)
                        
                        # Draw text with detection time - UPDATED
                        text_y = bbox_display[1] - 10
                        
                        # Background for text readability
                        text_bg_height = 100
                        cv2.rectangle(display_frame, 
                                    (bbox_display[0], bbox_display[1] - text_bg_height), 
                                    (bbox_display[2], bbox_display[1]), 
                                    (255, 0, 0), -1)
                        
                        # Text in white with detection time
                        cv2.putText(display_frame, f"{best_student.nama})", 
                                  (bbox_display[0] + 5, text_y - 70), 
                                  cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)
                        cv2.putText(display_frame, best_student.npm, 
                                  (bbox_display[0] + 5, text_y - 50), 
                                  cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
                        cv2.putText(display_frame, "SUDAH ABSEN", 
                                  (bbox_display[0] + 5, text_y - 30), 
                                  cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
                        cv2.putText(display_frame, f"Conf: {highest_similarity:.2f}", 
                                  (bbox_display[0] + 5, text_y - 10), 
                                  cv2.FONT_HERSHEY_SIMPLEX, 0.3, (255, 255, 255), 1)
                        
                    else:
                        # Can proceed with attendance
                        face_result['attendance_status'] = 'can_attend'
                        face_result['message'] = f'Dapat melakukan absen pertemuan {pertemuan}'
                        
                        # RECORD ATTENDANCE AUTOMATICALLY IN REAL-TIME MODE
                        if real_time:
                            try:
                                current_datetime = datetime.now()
                                current_time = current_datetime.time()
                                
                                # Use the scheduled day name
                                record_hari = scheduled_hari
                                
                                # Determine jadwal based on current time
                                jadwal = '07:30-09:30'  # Default
                                if current_time >= datetime.strptime('07:30', '%H:%M').time() and current_time < datetime.strptime('09:30', '%H:%M').time():
                                    jadwal = '07:30-09:30'
                                elif current_time >= datetime.strptime('10:00', '%H:%M').time() and current_time < datetime.strptime('12:00', '%H:%M').time():
                                    jadwal = '10:00-12:00'
                                elif current_time >= datetime.strptime('13:00', '%H:%M').time() and current_time < datetime.strptime('15:00', '%H:%M').time():
                                    jadwal = '13:00-15:00'
                                elif current_time >= datetime.strptime('15:30', '%H:%M').time() and current_time < datetime.strptime('17:30', '%H:%M').time():
                                    jadwal = '15:30-17:30'
                                
                                if existing_attendance:
                                    # UPDATE existing record
                                    existing_attendance.status_presensi = 'Present'
                                    existing_attendance.status_kehadiran = 'Hadir'
                                    existing_attendance.waktu_presensi = current_datetime
                                    existing_attendance.hari = record_hari
                                    existing_attendance.jadwal = jadwal
                                    
                                    logger.info(f"Updating existing attendance record for {best_student.nama} pertemuan {pertemuan}")
                                else:
                                    # CREATE new record
                                    new_attendance = Presensi(
                                        mahasiswa_id=best_student.id,
                                        kelas_id=kelas_id,
                                        mata_kuliah_id=mata_kuliah.id,
                                        tanggal=tanggal_obj,
                                        hari=record_hari,
                                        jadwal=jadwal,
                                        pertemuan=pertemuan,
                                        status_kehadiran='Hadir',
                                        status_presensi='Present',
                                        waktu_presensi=current_datetime
                                    )
                                    db.session.add(new_attendance)
                                    logger.info(f"Creating new attendance record for {best_student.nama} pertemuan {pertemuan}")
                                
                                # Commit the changes
                                db.session.commit()
                                
                                face_result['attendance_recorded'] = True
                                face_result['attendance_status'] = 'recorded'
                                face_result['message'] = f'Presensi berhasil dicatat pertemuan {pertemuan}'
                                face_result['attendance_time'] = current_datetime.strftime('%H:%M:%S')
                                
                                # Add to successful attendances with detection time - UPDATED
                                successful_attendances.append({
                                    'student': {
                                        'id': best_student.id,
                                        'nama': best_student.nama,
                                        'npm': best_student.npm
                                    },
                                    'waktu_presensi': current_datetime.strftime('%H:%M:%S'),
                                    'detection_time': round(individual_recognition_time, 3)  # NEW: Add detection time
                                })
                                
                                # Draw GREEN bounding box for successful attendance
                                cv2.rectangle(display_frame, 
                                            (bbox_display[0], bbox_display[1]), 
                                            (bbox_display[2], bbox_display[3]), 
                                            (0, 255, 0), 3)
                                
                                # Draw text with detection time - UPDATED
                                text_y = bbox_display[1] - 10
                                
                                # Background for text readability
                                text_bg_height = 120
                                cv2.rectangle(display_frame, 
                                            (bbox_display[0], bbox_display[1] - text_bg_height), 
                                            (bbox_display[2], bbox_display[1]), 
                                            (0, 255, 0), -1)
                                
                                # Text in white with detection time
                                cv2.putText(display_frame, f"{best_student.nama} ({individual_recognition_time:.3f}s)", 
                                          (bbox_display[0] + 5, text_y - 90), 
                                          cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)
                                cv2.putText(display_frame, best_student.npm, 
                                          (bbox_display[0] + 5, text_y - 70), 
                                          cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
                                cv2.putText(display_frame, "BERHASIL ABSEN", 
                                          (bbox_display[0] + 5, text_y - 50), 
                                          cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
                                # cv2.putText(display_frame, f"Conf: {highest_similarity:.2f}", 
                                #           (bbox_display[0] + 5, text_y - 30), 
                                #           cv2.FONT_HERSHEY_SIMPLEX, 0.3, (255, 255, 255), 1)
                                cv2.putText(display_frame, f"Time: {current_datetime.strftime('%H:%M:%S')}", 
                                          (bbox_display[0] + 5, text_y - 10), 
                                          cv2.FONT_HERSHEY_SIMPLEX, 0.3, (255, 255, 255), 1)
                                
                                logger.info(f"Attendance recorded successfully for {best_student.nama} in {individual_recognition_time:.3f}s")
                                
                            except Exception as e:
                                # Rollback on error
                                db.session.rollback()
                                logger.error(f"Error recording attendance: {e}")
                                
                                face_result['attendance_recorded'] = False
                                face_result['message'] = f'Gagal mencatat presensi: {str(e)}'
                                
                                # Draw YELLOW bounding box for error
                                cv2.rectangle(display_frame, 
                                            (bbox_display[0], bbox_display[1]), 
                                            (bbox_display[2], bbox_display[3]), 
                                            (0, 255, 255), 3)
                                
                                # Draw error text with detection time
                                text_y = bbox_display[1] - 10
                                cv2.rectangle(display_frame, 
                                            (bbox_display[0], bbox_display[1] - 100), 
                                            (bbox_display[2], bbox_display[1]), 
                                            (0, 255, 255), -1)
                                
                                cv2.putText(display_frame, f"{best_student.nama} ({individual_recognition_time:.3f}s)", 
                                          (bbox_display[0] + 5, text_y - 70), 
                                          cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 2)
                                cv2.putText(display_frame, "ERROR ABSEN", 
                                          (bbox_display[0] + 5, text_y - 50), 
                                          cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1)
                                cv2.putText(display_frame, "Coba lagi", 
                                          (bbox_display[0] + 5, text_y - 30), 
                                          cv2.FONT_HERSHEY_SIMPLEX, 0.3, (0, 0, 0), 1)
                        else:
                            # Non-real-time mode - just show recognized
                            # Draw GREEN bounding box for recognized face
                            cv2.rectangle(display_frame, 
                                        (bbox_display[0], bbox_display[1]), 
                                        (bbox_display[2], bbox_display[3]), 
                                        (0, 255, 0), 2)
                            
                            # Draw text with detection time
                            text_y = bbox_display[1] - 10
                            text_bg_height = 100
                            cv2.rectangle(display_frame, 
                                        (bbox_display[0], bbox_display[1] - text_bg_height), 
                                        (bbox_display[2], bbox_display[1]), 
                                        (0, 255, 0), -1)
                            
                            cv2.putText(display_frame, f"{best_student.nama} ({individual_recognition_time:.3f}s)", 
                                      (bbox_display[0] + 5, text_y - 70), 
                                      cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)
                            cv2.putText(display_frame, best_student.npm, 
                                      (bbox_display[0] + 5, text_y - 50), 
                                      cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
                            cv2.putText(display_frame, "SIAP ABSEN", 
                                      (bbox_display[0] + 5, text_y - 30), 
                                      cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
                            cv2.putText(display_frame, f"Deteksi: {individual_recognition_time:.3f}s", 
                                      (bbox_display[0] + 5, text_y - 10), 
                                      cv2.FONT_HERSHEY_SIMPLEX, 0.3, (255, 255, 255), 1)
                        
                except Exception as db_error:
                    # Make sure to rollback any pending transaction
                    try:
                        db.session.rollback()
                    except:
                        pass
                        
                    logger.error(f"Database error: {db_error}")
                    face_result['message'] = f'Error database: {str(db_error)}'
                    
                    # Draw RED bounding box for database error
                    cv2.rectangle(display_frame, 
                                (bbox_display[0], bbox_display[1]), 
                                (bbox_display[2], bbox_display[3]), 
                                (0, 0, 255), 3)
                    
                    # Draw error text with detection time
                    text_y = bbox_display[1] - 10
                    cv2.rectangle(display_frame, 
                                (bbox_display[0], bbox_display[1] - 80), 
                                (bbox_display[2], bbox_display[1]), 
                                (0, 0, 255), -1)
                    
                    cv2.putText(display_frame, f"ERROR ({individual_recognition_time:.3f}s)", 
                              (bbox_display[0] + 5, text_y - 50), 
                              cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
                    cv2.putText(display_frame, "DATABASE ERROR", 
                              (bbox_display[0] + 5, text_y - 30), 
                              cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
                    cv2.putText(display_frame, "Hubungi admin", 
                              (bbox_display[0] + 5, text_y - 10), 
                              cv2.FONT_HERSHEY_SIMPLEX, 0.3, (255, 255, 255), 1)
            else:
                # Face detected but not recognized or not enrolled in this class
                logger.info(f"Face {face_idx + 1} detected but not recognized or not enrolled in this class")
                
                # Draw RED bounding box for unrecognized face
                cv2.rectangle(display_frame, 
                            (bbox_display[0], bbox_display[1]), 
                            (bbox_display[2], bbox_display[3]), 
                            (0, 0, 255), 2)
                
                # Draw text with detection time
                text_y = bbox_display[1] - 10
                text_bg_height = 100
                cv2.rectangle(display_frame, 
                            (bbox_display[0], bbox_display[1] - text_bg_height), 
                            (bbox_display[2], bbox_display[1]), 
                            (0, 0, 255), -1)
                
                cv2.putText(display_frame, f"TIDAK DIKENAL)", 
                          (bbox_display[0] + 5, text_y - 70), 
                          cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 2)
                cv2.putText(display_frame, "atau tidak terdaftar", 
                          (bbox_display[0] + 5, text_y - 50), 
                          cv2.FONT_HERSHEY_SIMPLEX, 0.3, (255, 255, 255), 1)
                # cv2.putText(display_frame, f"Sim: {highest_similarity:.2f}", 
                #           (bbox_display[0] + 5, text_y - 30), 
                #           cv2.FONT_HERSHEY_SIMPLEX, 0.3, (255, 255, 255), 1)
                # cv2.putText(display_frame, f"Deteksi: {individual_recognition_time:.3f}s", 
                #           (bbox_display[0] + 5, text_y - 10), 
                #           cv2.FONT_HERSHEY_SIMPLEX, 0.3, (255, 255, 255), 1)
                
                if best_student_name:
                    face_result['message'] = f'Wajah dikenali sebagai {best_student_name} namun tidak terdaftar di kelas ini (deteksi: {individual_recognition_time:.3f}s)'
                else:
                    face_result['message'] = f'Wajah tidak dikenali atau tidak terdaftar di kelas ini (deteksi: {individual_recognition_time:.3f}s)'
            
            # Add face result to list
            recognized_faces.append(face_result)
        
        # Calculate total recognition time
        total_recognition_time = time.time() - recognition_start_time
        
        # Encode frame with all bounding boxes
        try:
            height, width = display_frame.shape[:2]
            if width > 640:
                scale = 640 / width
                new_width = 640
                new_height = int(height * scale)
                display_frame = cv2.resize(display_frame, (new_width, new_height))
                
            encode_param = [cv2.IMWRITE_JPEG_QUALITY, 70]
            _, buffer = cv2.imencode('.jpg', display_frame, encode_param)
            frame_base64 = base64.b64encode(buffer).decode('utf-8')
            
        except Exception as e:
            logger.error(f"Error encoding frame with bounding boxes: {e}")
            return jsonify({
                'success': False, 
                'message': 'Gagal mengenkode gambar dengan bounding box'
            }), 500
        
        # Prepare response
        total_faces = len(faces)
        recognized_count = sum(1 for face in recognized_faces if face['recognized'])
        attendance_recorded_count = sum(1 for face in recognized_faces if face['attendance_recorded'])
        already_attended_count = sum(1 for face in recognized_faces if face['already_attended'])
        
        # Generate summary message with timing info
        if total_faces == 0:
            message = 'Tidak ada wajah yang terdeteksi'
        elif recognized_count == 0:
            message = f'{total_faces} wajah terdeteksi, tidak ada yang dikenali (total: {total_recognition_time:.3f}s)'
        else:
            message_parts = []
            if attendance_recorded_count > 0:
                message_parts.append(f'{attendance_recorded_count} berhasil absen')
            if already_attended_count > 0:
                message_parts.append(f'{already_attended_count} sudah absen')
            if recognized_count - attendance_recorded_count - already_attended_count > 0:
                message_parts.append(f'{recognized_count - attendance_recorded_count - already_attended_count} dikenali tapi belum absen')
            if total_faces - recognized_count > 0:
                message_parts.append(f'{total_faces - recognized_count} tidak dikenali')
            
            message = f'{total_faces} wajah terdeteksi: ' + ', '.join(message_parts) + f' (total: {total_recognition_time:.3f}s)'
        
        logger.info(f"Multi-face processing complete: {message}")

        system_end_time = time.time()
        total_process_time = system_end_time - system_start_time

        if total_process_time > 0:
            total_system_fps = 1.0 / total_process_time

            # Print output ke terminal dengan format yang jelas
            print("\n" + "="*50)
            print(f" [PERFORMANCE REPORT]")
            print(f" --------------------------------------------------")
            print(f" | Total System FPS      : {total_system_fps:.2f} FPS")
            print(f" | Total Processing Time : {total_process_time:.4f} s")
            print(f" | Face Detection Time   : {face_detection_time:.4f} s")
            # Menghitung sisa waktu (Database, Logic, Encoding, dll)
            overhead_time = total_process_time - face_detection_time - total_recognition_time
            if overhead_time < 0: overhead_time = 0
            print(f" | Recognition Time      : {total_recognition_time:.4f} s")
            print(f" | System Overhead       : {overhead_time:.4f} s")
            print(f" | Detected Faces        : {total_faces}")
            print("="*50 + "\n")
        # --------------------------------------------------------
        
        return jsonify({
            'success': True,
            'faces_detected': total_faces,
            'frame_base64': frame_base64,
            'recognized_faces': recognized_faces,
            'can_proceed': recognized_count > 0,
            'attendance_recorded': attendance_recorded_count > 0,
            'message': message,
            'pertemuan': pertemuan,
            'tanggal': tanggal_obj.strftime('%Y-%m-%d'),
            'process_time': face_detection_time,
            'recognition_time': round(total_recognition_time, 3),  # NEW: Total recognition time
            'stats': {
                'total_faces': total_faces,
                'recognized': recognized_count,
                'attendance_recorded': attendance_recorded_count,
                'already_attended': already_attended_count,
                'unrecognized': total_faces - recognized_count
            },
            'successful_attendances': successful_attendances
        })
        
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
        db.session.commit()
        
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