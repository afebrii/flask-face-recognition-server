from flask import Blueprint, request, jsonify
from app import db
from app.models.subject_models import MataKuliah
from app.models.class_models import Kelas, KelasMataKuliah, MahasiswaKelas
from app.models.attendance_models import Presensi
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from datetime import datetime
from app.routes.auth import token_required

mata_kuliah_bp = Blueprint('mata_kuliah', __name__, url_prefix='/api/mata-kuliah')

def get_user_role(current_user):
    """
    Helper function to get user role from different user types
    """
    # Check if it's Admin object
    if hasattr(current_user, '__tablename__') and current_user.__tablename__ == 'admin':
        return 'admin'
    # Check if it's Dosen object
    elif hasattr(current_user, '__tablename__') and current_user.__tablename__ == 'dosen':
        return 'dosen'
    # Check if it's Mahasiswa object
    elif hasattr(current_user, '__tablename__') and current_user.__tablename__ == 'mahasiswa':
        return 'mahasiswa'
    # If it has role attribute directly
    elif hasattr(current_user, 'role'):
        return current_user.role
    else:
        return None

# GET mata kuliah by dosen_id (untuk dropdown di AddPertemuan)
@mata_kuliah_bp.route('/by-dosen/<int:dosen_id>', methods=['GET'])
@token_required
def get_mata_kuliah_by_dosen(current_user, dosen_id):
    """
    Get semua mata kuliah yang diampu oleh dosen tertentu
    Digunakan untuk dropdown mata kuliah di AddPertemuan
    """
    try:
        user_role = get_user_role(current_user)
        
        # Validasi: hanya dosen yang bersangkutan atau admin yang bisa akses
        if user_role != 'admin' and current_user.id != dosen_id:
            return jsonify({
                'success': False,
                'message': 'Tidak memiliki akses untuk melihat mata kuliah dosen ini'
            }), 403

        mata_kuliah_list = MataKuliah.query.filter_by(dosen_id=dosen_id).order_by(
            MataKuliah.semester.asc(), 
            MataKuliah.nama.asc()
        ).all()

        result = []
        for mk in mata_kuliah_list:
            result.append({
                'id': mk.id,
                'kode': mk.kode,
                'nama': mk.nama,
                'sks': mk.sks,
                'semester': mk.semester,
                'tahun_ajaran': mk.tahun_ajaran,
                'dosen_id': mk.dosen_id,
                'created_at': mk.created_at.isoformat() if mk.created_at else None
            })

        return jsonify({
            'success': True,
            'mata_kuliah': result,
            'total': len(result)
        }), 200

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Error getting mata kuliah: {str(e)}'
        }), 500


# GET kelas yang terkait dengan mata kuliah (IMPROVED - menggunakan relasi kelas_mata_kuliah)
@mata_kuliah_bp.route('/<int:mk_id>/kelas', methods=['GET'])
@token_required
def get_kelas_by_mata_kuliah(current_user, mk_id):
    """
    Get semua kelas yang terdaftar pada mata kuliah tertentu
    Menggunakan relasi kelas_mata_kuliah
    Digunakan untuk dropdown kelas di AddPertemuan setelah mata kuliah dipilih
    """
    try:
        user_role = get_user_role(current_user)
        
        # Validasi mata kuliah exists
        mata_kuliah = MataKuliah.query.get(mk_id)
        if not mata_kuliah:
            return jsonify({
                'success': False,
                'message': 'Mata kuliah tidak ditemukan'
            }), 404

        # Validasi akses: hanya dosen yang mengampu atau admin
        if user_role != 'admin' and mata_kuliah.dosen_id != current_user.id:
            return jsonify({
                'success': False,
                'message': 'Tidak memiliki akses untuk mata kuliah ini'
            }), 403

        # Query kelas melalui relasi kelas_mata_kuliah
        kelas_relations = KelasMataKuliah.query.filter_by(mata_kuliah_id=mk_id).all()
        
        if not kelas_relations:
            return jsonify({
                'success': True,
                'kelas': [],
                'message': 'Tidak ada kelas yang terdaftar pada mata kuliah ini',
                'total': 0
            }), 200

        kelas_list = []
        for rel in kelas_relations:
            kelas = rel.kelas
            kelas_list.append({
                'id': kelas.id,
                'nama_kelas': kelas.nama_kelas,
                'semester': kelas.semester,
                'tahun_ajaran': kelas.tahun_ajaran,
                'created_at': kelas.created_at.isoformat() if kelas.created_at else None
            })

        # Sort berdasarkan nama kelas
        kelas_list.sort(key=lambda x: x['nama_kelas'])

        return jsonify({
            'success': True,
            'kelas': kelas_list,
            'total': len(kelas_list)
        }), 200

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Error getting kelas for mata kuliah: {str(e)}'
        }), 500


# GET all mata kuliah (IMPROVED dengan filter)
@mata_kuliah_bp.route('/all', methods=['GET'])
@token_required
def get_all_mata_kuliah(current_user):
    try:
        user_role = get_user_role(current_user)
        
        semester = request.args.get('semester', type=int)
        search = request.args.get('search', '', type=str)
        dosen_id = request.args.get('dosen_id', type=int)
        kelas_id = request.args.get('kelas_id', type=int)

        query = MataKuliah.query

        # Filter berdasarkan dosen_id jika ada
        if dosen_id is not None:
            # Validasi akses
            if user_role != 'admin' and current_user.id != dosen_id:
                return jsonify({
                    'success': False,
                    'message': 'Tidak memiliki akses'
                }), 403
            query = query.filter(MataKuliah.dosen_id == dosen_id)

        # Filter berdasarkan kelas_id jika ada (join dengan tabel junction)
        if kelas_id is not None:
            query = query.join(KelasMataKuliah).filter(KelasMataKuliah.kelas_id == kelas_id)

        if semester is not None:
            query = query.filter(MataKuliah.semester == semester)

        if search:
            query = query.filter(
                or_(
                    MataKuliah.kode.ilike(f'%{search}%'),
                    MataKuliah.nama.ilike(f'%{search}%')
                )
            )

        query = query.order_by(MataKuliah.semester.asc(), MataKuliah.nama.asc())

        mata_kuliah_list = []
        for mk in query.all():
            mata_kuliah_list.append({
                'id': mk.id,
                'kode': mk.kode,
                'nama': mk.nama,
                'sks': mk.sks,
                'semester': mk.semester,
                'tahun_ajaran': mk.tahun_ajaran,
                'dosen_id': mk.dosen_id,
                'created_at': mk.created_at.isoformat() if mk.created_at else None
            })

        return jsonify({
            'success': True,
            'mata_kuliah': mata_kuliah_list,
            'total': len(mata_kuliah_list)
        }), 200

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Error getting mata kuliah: {str(e)}'
        }), 500


# GET mata kuliah with pagination
@mata_kuliah_bp.route('/', methods=['GET'])
@token_required
def get_mata_kuliah_paginated(current_user):
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 10, type=int)
        semester = request.args.get('semester', type=int)
        search = request.args.get('search', '', type=str)

        query = MataKuliah.query

        if semester is not None:
            query = query.filter(MataKuliah.semester == semester)

        if search:
            query = query.filter(
                or_(
                    MataKuliah.kode.ilike(f'%{search}%'),
                    MataKuliah.nama.ilike(f'%{search}%')
                )
            )

        query = query.order_by(MataKuliah.semester.asc(), MataKuliah.nama.asc())

        pagination = query.paginate(page=page, per_page=per_page, error_out=False)

        data = []
        for mk in pagination.items:
            data.append({
                'id': mk.id,
                'kode': mk.kode,
                'nama': mk.nama,
                'sks': mk.sks,
                'semester': mk.semester,
                'tahun_ajaran': mk.tahun_ajaran,
                'dosen_id': mk.dosen_id,
                'created_at': mk.created_at.isoformat() if mk.created_at else None
            })

        return jsonify({
            'success': True,
            'data': data,
            'pagination': {
                'page': pagination.page,
                'per_page': pagination.per_page,
                'total': pagination.total,
                'pages': pagination.pages,
                'has_prev': pagination.has_prev,
                'has_next': pagination.has_next
            }
        }), 200

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Error getting mata kuliah: {str(e)}'
        }), 500


# GET mata kuliah by ID
@mata_kuliah_bp.route('/<int:mk_id>', methods=['GET'])
@token_required
def get_mata_kuliah_by_id(current_user, mk_id):
    try:
        user_role = get_user_role(current_user)
        
        mk = MataKuliah.query.get_or_404(mk_id)
        
        # Validasi akses
        if user_role != 'admin' and mk.dosen_id != current_user.id:
            return jsonify({
                'success': False,
                'message': 'Tidak memiliki akses'
            }), 403
        
        mata_kuliah_data = {
            'id': mk.id,
            'kode': mk.kode,
            'nama': mk.nama,
            'sks': mk.sks,
            'semester': mk.semester,
            'tahun_ajaran': mk.tahun_ajaran,
            'dosen_id': mk.dosen_id,
            'created_at': mk.created_at.isoformat() if mk.created_at else None
        }
        
        return jsonify({
            'success': True,
            'mata_kuliah': mata_kuliah_data
        }), 200
        
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Error getting mata kuliah: {str(e)}'
        }), 500

# POST create new mata kuliah
@mata_kuliah_bp.route('/', methods=['POST'])
@token_required
def create_mata_kuliah(current_user):
    try:
        user_role = get_user_role(current_user)
        
        # Only admin can create mata kuliah
        if user_role != 'admin':
            return jsonify({
                'success': False,
                'message': 'Hanya admin yang dapat membuat mata kuliah'
            }), 403

        data = request.get_json()
        mk = MataKuliah(
            kode=data['kode'],
            nama=data['nama'],
            sks=data['sks'],
            dosen_id=data['dosen_id'],
            semester=data['semester'],
            tahun_ajaran=data['tahun_ajaran']
        )
        db.session.add(mk)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Mata kuliah berhasil dibuat'}), 201

    except IntegrityError as ie:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Kode sudah terdaftar'}), 400

    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Error creating: {str(e)}'}), 500

# PUT update mata kuliah
@mata_kuliah_bp.route('/<int:mk_id>', methods=['PUT'])
@token_required
def update_mata_kuliah(current_user, mk_id):
    try:
        user_role = get_user_role(current_user)
        
        # Only admin can update mata kuliah
        if user_role != 'admin':
            return jsonify({
                'success': False,
                'message': 'Hanya admin yang dapat mengubah mata kuliah'
            }), 403

        mk = MataKuliah.query.get_or_404(mk_id)
        data = request.get_json()

        mk.kode = data.get('kode', mk.kode)
        mk.nama = data.get('nama', mk.nama)
        mk.sks = data.get('sks', mk.sks)
        mk.semester = data.get('semester', mk.semester)
        mk.tahun_ajaran = data.get('tahun_ajaran', mk.tahun_ajaran)
        mk.dosen_id = data.get('dosen_id', mk.dosen_id)

        db.session.commit()
        return jsonify({'success': True, 'message': 'Mata kuliah berhasil diperbarui'}), 200

    except IntegrityError:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Kode sudah terdaftar'}), 400

    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Error updating: {str(e)}'}), 500

# POST tambah kelas ke mata kuliah
@mata_kuliah_bp.route('/<int:mk_id>/kelas/<int:kelas_id>', methods=['POST'])
@token_required
def add_kelas_to_mata_kuliah(current_user, mk_id, kelas_id):
    """
    Tambah kelas ke mata kuliah
    """
    try:
        user_role = get_user_role(current_user)
        
        # Only admin can manage kelas-mata kuliah relationship
        if user_role != 'admin':
            return jsonify({
                'success': False,
                'message': 'Hanya admin yang dapat mengelola relasi kelas-mata kuliah'
            }), 403

        mata_kuliah = MataKuliah.query.get(mk_id)
        if not mata_kuliah:
            return jsonify({
                'success': False,
                'message': 'Mata kuliah tidak ditemukan'
            }), 404

        kelas = Kelas.query.get(kelas_id)
        if not kelas:
            return jsonify({
                'success': False,
                'message': 'Kelas tidak ditemukan'
            }), 404

        # Check if relation already exists
        existing = KelasMataKuliah.query.filter_by(
            mata_kuliah_id=mk_id,
            kelas_id=kelas_id
        ).first()
        
        if existing:
            return jsonify({
                'success': False,
                'message': 'Kelas sudah terdaftar pada mata kuliah ini'
            }), 400

        # Create new relation
        new_relation = KelasMataKuliah(
            mata_kuliah_id=mk_id,
            kelas_id=kelas_id
        )
        
        db.session.add(new_relation)
        db.session.commit()

        return jsonify({
            'success': True,
            'message': 'Kelas berhasil ditambahkan ke mata kuliah'
        }), 201

    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'Error adding class to subject: {str(e)}'
        }), 500

@mata_kuliah_bp.route('/<int:id>', methods=['DELETE'])
@token_required
def delete_mata_kuliah(current_user, id):
    try:
        user_role = get_user_role(current_user)
        
        if user_role != 'admin':
            return jsonify({
                'success': False,
                'message': 'Hanya admin yang dapat menghapus mata kuliah'
            }), 403

        # Cari mata kuliah
        mata_kuliah = MataKuliah.query.get(id)
        if not mata_kuliah:
            return jsonify({
                'success': False,
                'message': 'Mata kuliah tidak ditemukan'
            }), 404

        # PERBAIKAN: Manual cleanup untuk menghindari constraint error
        try:
            # 1. Hapus semua presensi yang terkait
            presensi_records = Presensi.query.filter_by(mata_kuliah_id=id).all()
            for presensi in presensi_records:
                db.session.delete(presensi)
            
            # 2. Hapus semua relasi kelas-mata kuliah
            kelas_mk_relations = KelasMataKuliah.query.filter_by(mata_kuliah_id=id).all()
            for relation in kelas_mk_relations:
                db.session.delete(relation)
            
            # 3. Flush untuk memastikan dependent records terhapus
            db.session.flush()
            
            # 4. Baru hapus mata kuliah
            db.session.delete(mata_kuliah)
            
            # 5. Commit semua perubahan
            db.session.commit()

            return jsonify({
                'success': True,
                'message': 'Mata kuliah berhasil dihapus'
            }), 200

        except Exception as delete_error:
            db.session.rollback()
            print(f"Delete error details: {delete_error}")
            return jsonify({
                'success': False,
                'message': f'Error menghapus mata kuliah: {str(delete_error)}'
            }), 500

    except Exception as e:
        db.session.rollback()
        print(f"General error: {e}")
        return jsonify({
            'success': False,
            'message': f'Error: {str(e)}'
        }), 500

# GET kelas yang sudah assigned ke mata kuliah (for admin/management)
@mata_kuliah_bp.route('/<int:mk_id>/assigned-kelas', methods=['GET'])
@token_required
def get_assigned_kelas(current_user, mk_id):
    """
    Get semua kelas yang sudah terdaftar pada mata kuliah tertentu
    """
    try:
        mata_kuliah = MataKuliah.query.get(mk_id)
        if not mata_kuliah:
            return jsonify({
                'success': False,
                'message': 'Mata kuliah tidak ditemukan'
            }), 404

        # Query kelas yang sudah assigned
        assigned_relations = KelasMataKuliah.query.filter_by(mata_kuliah_id=mk_id).all()
        
        assigned_kelas = []
        for rel in assigned_relations:
            kelas = rel.kelas
            assigned_kelas.append({
                'id': kelas.id,
                'nama_kelas': kelas.nama_kelas,
                'semester': kelas.semester,
                'tahun_ajaran': kelas.tahun_ajaran,
                'created_at': kelas.created_at.isoformat() if kelas.created_at else None
            })

        return jsonify({
            'success': True,
            'assigned_kelas': assigned_kelas,
            'total': len(assigned_kelas)
        }), 200

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Error getting assigned classes: {str(e)}'
        }), 500

# GET kelas yang tersedia untuk ditambahkan ke mata kuliah (for admin)
@mata_kuliah_bp.route('/<int:mk_id>/available-kelas', methods=['GET'])
@token_required
def get_available_kelas(current_user, mk_id):
    """
    Get semua kelas yang belum terdaftar pada mata kuliah tertentu
    """
    try:
        mata_kuliah = MataKuliah.query.get(mk_id)
        if not mata_kuliah:
            return jsonify({
                'success': False,
                'message': 'Mata kuliah tidak ditemukan'
            }), 404

        # Get semua kelas
        all_kelas = Kelas.query.all()
        
        # Get kelas yang sudah assigned
        assigned_kelas_ids = [rel.kelas_id for rel in KelasMataKuliah.query.filter_by(mata_kuliah_id=mk_id).all()]
        
        # Filter kelas yang belum assigned
        available_kelas = []
        for kelas in all_kelas:
            if kelas.id not in assigned_kelas_ids:
                available_kelas.append({
                    'id': kelas.id,
                    'nama_kelas': kelas.nama_kelas,
                    'semester': kelas.semester,
                    'tahun_ajaran': kelas.tahun_ajaran,
                    'created_at': kelas.created_at.isoformat() if kelas.created_at else None
                })

        return jsonify({
            'success': True,
            'available_kelas': available_kelas,
            'total': len(available_kelas)
        }), 200

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Error getting available classes: {str(e)}'
        }), 500
        
# GET semua data sekaligus (mata kuliah + kelas assigned + available)
@mata_kuliah_bp.route('/<int:mk_id>/manage-kelas', methods=['GET'])
@token_required
def get_mata_kuliah_kelas_data(current_user, mk_id):
    """
    Get semua data yang diperlukan untuk halaman manage kelas mata kuliah
    """
    try:
        mata_kuliah = MataKuliah.query.get(mk_id)
        if not mata_kuliah:
            return jsonify({
                'success': False,
                'message': 'Mata kuliah tidak ditemukan'
            }), 404

        # Get assigned kelas
        assigned_relations = KelasMataKuliah.query.filter_by(mata_kuliah_id=mk_id).all()
        assigned_kelas = []
        assigned_kelas_ids = []
        
        for rel in assigned_relations:
            kelas = rel.kelas
            assigned_kelas_ids.append(kelas.id)
            assigned_kelas.append({
                'id': kelas.id,
                'nama_kelas': kelas.nama_kelas,
                'semester': kelas.semester,
                'tahun_ajaran': kelas.tahun_ajaran,
                'created_at': kelas.created_at.isoformat() if kelas.created_at else None
            })

        # Get available kelas (all kelas minus assigned ones)
        all_kelas = Kelas.query.all()
        available_kelas = []
        
        for kelas in all_kelas:
            if kelas.id not in assigned_kelas_ids:
                available_kelas.append({
                    'id': kelas.id,
                    'nama_kelas': kelas.nama_kelas,
                    'semester': kelas.semester,
                    'tahun_ajaran': kelas.tahun_ajaran,
                    'created_at': kelas.created_at.isoformat() if kelas.created_at else None
                })

        return jsonify({
            'success': True,
            'mata_kuliah': {
                'id': mata_kuliah.id,
                'kode': mata_kuliah.kode,
                'nama': mata_kuliah.nama,
                'sks': mata_kuliah.sks,
                'semester': mata_kuliah.semester,
                'tahun_ajaran': mata_kuliah.tahun_ajaran,
                'dosen_id': mata_kuliah.dosen_id,
                'created_at': mata_kuliah.created_at.isoformat() if mata_kuliah.created_at else None
            },
            'assigned_kelas': assigned_kelas,
            'available_kelas': available_kelas,
            'totals': {
                'assigned': len(assigned_kelas),
                'available': len(available_kelas),
                'total_kelas': len(all_kelas)
            }
        }), 200

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Error getting mata kuliah kelas data: {str(e)}'
        }), 500
        
@mata_kuliah_bp.route('/kode/<string:kode>', methods=['GET'])
@token_required
def get_mata_kuliah_by_kode(current_user, kode):
    """
    Get mata kuliah by kode
    """
    try:
        mata_kuliah = MataKuliah.query.filter_by(kode=kode).first()
        if not mata_kuliah:
            return jsonify({
                'success': False,
                'message': 'Mata kuliah tidak ditemukan'
            }), 404

        return jsonify({
            'success': True,
            'mataKuliah': {
                'id': mata_kuliah.id,
                'kode': mata_kuliah.kode,
                'nama': mata_kuliah.nama,
                'sks': mata_kuliah.sks,
                'semester': mata_kuliah.semester,
                'tahun_ajaran': mata_kuliah.tahun_ajaran,
                'dosen_id': mata_kuliah.dosen_id,
                'created_at': mata_kuliah.created_at.isoformat() if mata_kuliah.created_at else None
            }
        }), 200

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Error getting mata kuliah: {str(e)}'
        }), 500
        
# DELETE hapus kelas dari mata kuliah
@mata_kuliah_bp.route('/<int:mk_id>/kelas/<int:kelas_id>', methods=['DELETE'])
@token_required
def remove_kelas_from_mata_kuliah(current_user, mk_id, kelas_id):
    """
    Hapus kelas dari mata kuliah
    """
    try:
        user_role = get_user_role(current_user)
        
        # Only admin can manage kelas-mata kuliah relationship
        if user_role != 'admin':
            return jsonify({
                'success': False,
                'message': 'Hanya admin yang dapat mengelola relasi kelas-mata kuliah'
            }), 403

        mata_kuliah = MataKuliah.query.get(mk_id)
        if not mata_kuliah:
            return jsonify({
                'success': False,
                'message': 'Mata kuliah tidak ditemukan'
            }), 404

        kelas = Kelas.query.get(kelas_id)
        if not kelas:
            return jsonify({
                'success': False,
                'message': 'Kelas tidak ditemukan'
            }), 404

        # Find existing relation
        existing_relation = KelasMataKuliah.query.filter_by(
            mata_kuliah_id=mk_id,
            kelas_id=kelas_id
        ).first()
        
        if not existing_relation:
            return jsonify({
                'success': False,
                'message': 'Kelas tidak terdaftar pada mata kuliah ini'
            }), 400

        # Delete the relation
        db.session.delete(existing_relation)
        db.session.commit()

        return jsonify({
            'success': True,
            'message': 'Kelas berhasil dihapus dari mata kuliah'
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'Error removing class from subject: {str(e)}'
        }), 500