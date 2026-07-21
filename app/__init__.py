from flask import Flask, request, jsonify
from flask_cors import CORS
from config import Config
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_socketio import SocketIO
from flask import send_from_directory
import os
import logging

db = SQLAlchemy()
migrate = Migrate()
socketio = SocketIO(cors_allowed_origins="*")

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    # Disable automatic trailing slash redirect
    app.url_map.strict_slashes = False
    
    # SIMPLIFIED CORS configuration - let flask-cors handle everything
    CORS(app, 
         origins=["http://localhost:3000", "http://localhost:5173", "http://127.0.0.1:3000", "http://127.0.0.1:5173"],
         methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
         allow_headers=["Content-Type", "Authorization", "X-Requested-With"],
         supports_credentials=True,
         max_age=86400
    )

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    socketio.init_app(app)

    # IMPORT ALL MODELS BEFORE CREATING TABLES
    with app.app_context():
        from app.models import user_models, class_models
        try:
            from app.models import subject_models
        except ImportError:
            pass

    # Register all blueprints
    from app.routes.auth import auth_bp
    app.register_blueprint(auth_bp, url_prefix='/api/auth')

    from app.routes.admin import admin_auth_bp
    app.register_blueprint(admin_auth_bp, url_prefix='/api/auth')

    from app.routes.classes import classes_bp
    app.register_blueprint(classes_bp, url_prefix='/api/classes')

    from app.routes.lecturer import dosen_bp
    app.register_blueprint(dosen_bp, url_prefix='/api/dosen')
    
    from app.routes.student import mahasiswa_bp
    app.register_blueprint(mahasiswa_bp, url_prefix='/api/mahasiswa')
    
    from app.routes.facescan import face_scan_bp
    app.register_blueprint(face_scan_bp, url_prefix='/api/face-scan')
    
    from app.routes.subject import mata_kuliah_bp
    app.register_blueprint(mata_kuliah_bp, url_prefix='/api/mata-kuliah')
    
    from app.routes.attendance import attendance_bp
    app.register_blueprint(attendance_bp, url_prefix='/api/presensi')
    
    from app.routes.subjectclass import kelas_mata_kuliah_bp
    app.register_blueprint(kelas_mata_kuliah_bp, url_prefix='/api/kelas-mata-kuliah')

    # Health check endpoint
    @app.route('/api/health')
    def health_check():
        return jsonify({'status': 'OK', 'message': 'Server is running'})

    @app.route('/uploads/<path:filename>')
    def static_files(filename):
        """Serve files from the uploads directory with better error handling."""
        try:
            # Normalisasi path - ganti backslash dengan forward slash
            normalized_filename = filename.replace('\\', '/')
            
            # Coba beberapa kemungkinan lokasi uploads directory
            possible_uploads_dirs = [
                os.path.join(app.root_path, 'uploads'),  # server/app/uploads
                os.path.join(os.path.dirname(app.root_path), 'uploads'),  # server/uploads
                os.path.join(app.root_path, '..', 'uploads'),  # server/uploads (alternative)
            ]
            
            uploads_dir = None
            for dir_path in possible_uploads_dirs:
                if os.path.exists(dir_path):
                    uploads_dir = dir_path
                    logger.info(f"Found uploads directory at: {uploads_dir}")
                    break
            
            if not uploads_dir:
                logger.error(f"Uploads directory not found. Tried: {possible_uploads_dirs}")
                return jsonify({"error": "Uploads directory not found"}), 404
            
            # Full path ke file
            full_path = os.path.join(uploads_dir, normalized_filename.replace('/', os.sep))
            
            logger.info(f"Attempting to serve file: {full_path}")
            
            # Cek apakah file ada
            if not os.path.exists(full_path):
                logger.error(f"File not found: {full_path}")
                return jsonify({"error": "File not found"}), 404
            
            # Dapatkan directory dan filename
            directory = os.path.dirname(full_path)
            filename_only = os.path.basename(full_path)
            
            return send_from_directory(directory, filename_only)
            
        except Exception as e:
            logger.error(f"Error serving file {filename}: {e}")
            return jsonify({"error": "Internal server error"}), 500


    @app.route('/uploads/faces/<student_id>/<filename>')
    def serve_face_photo(student_id, filename):
        """Alternative route specifically for face photos - support both NPM and ID."""
        try:
            # PERBAIKAN: Coba beberapa kemungkinan lokasi dengan student_id yang bisa berupa NPM atau ID
            possible_base_dirs = [
                app.root_path,  # server/app
                os.path.dirname(app.root_path),  # server
            ]
            
            uploads_dir = None
            found_path = None
            
            for base_dir in possible_base_dirs:
                test_dir = os.path.join(base_dir, 'uploads', 'faces', student_id)
                logger.info(f"Testing directory: {test_dir}")
                if os.path.exists(test_dir):
                    uploads_dir = test_dir
                    found_path = test_dir
                    logger.info(f"Found student photos directory at: {uploads_dir}")
                    break
            
            if not uploads_dir:
                logger.error(f"Directory not found for student {student_id}")
                logger.error(f"Tried directories: {[os.path.join(bd, 'uploads', 'faces', student_id) for bd in possible_base_dirs]}")
                return jsonify({"error": f"Directory not found for student {student_id}"}), 404
                    
            file_path = os.path.join(uploads_dir, filename)
            
            if not os.path.exists(file_path):
                logger.error(f"File not found: {file_path}")
                return jsonify({"error": f"File not found: {filename}"}), 404
            
            logger.info(f"Serving face photo: {file_path}")
            return send_from_directory(uploads_dir, filename)
            
        except Exception as e:
            logger.error(f"Error serving face photo {student_id}/{filename}: {e}")
            return jsonify({"error": "Internal server error"}), 500

    # Debug route untuk melihat semua routes
    @app.route('/debug/routes')
    def list_routes():
        import urllib.parse
        output = []
        for rule in app.url_map.iter_rules():
            options = {}
            for arg in rule.arguments:
                options[arg] = "[{0}]".format(arg)
            methods = ','.join(rule.methods)
            url = urllib.parse.unquote(rule.rule)
            output.append({
                'endpoint': rule.endpoint,
                'methods': methods,
                'url': url
            })
        return {'routes': output}

    # Debug route untuk cek file system
    @app.route('/debug/files/<student_id>')
    def debug_files(student_id):
        """Debug route to check what files exist for a student."""
        try:
            uploads_dir = os.path.join(app.root_path, 'uploads', 'faces', student_id)
            
            if not os.path.exists(uploads_dir):
                return jsonify({
                    "error": f"Directory not found: {uploads_dir}",
                    "app_root": app.root_path
                })
            
            files = os.listdir(uploads_dir)
            file_info = []
            
            for file in files:
                file_path = os.path.join(uploads_dir, file)
                file_info.append({
                    "name": file,
                    "path": file_path,
                    "exists": os.path.exists(file_path),
                    "size": os.path.getsize(file_path) if os.path.exists(file_path) else 0
                })
            
            return jsonify({
                "directory": uploads_dir,
                "files": file_info,
                "total_files": len(files)
            })
            
        except Exception as e:
            return jsonify({"error": str(e)})

    return app