from flask import Blueprint, request, jsonify, current_app
from werkzeug.security import generate_password_hash, check_password_hash
import jwt
from datetime import datetime, timedelta, timezone
from functools import wraps
from app.models.user_models import Dosen, Admin
from app import db

auth_bp = Blueprint('auth', __name__)

# Token decorator
# Token decorator yang sudah diperbaiki
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        # Skip token validation untuk OPTIONS request (CORS preflight)
        if request.method == 'OPTIONS':
            return jsonify({'message': 'OK'}), 200
        
        token = request.headers.get('Authorization')
        if token and token.startswith("Bearer "):
            token = token.split(" ")[1]

        if not token:
            return jsonify({'message': 'Token tidak ditemukan!'}), 401

        try:
            data = jwt.decode(token, current_app.config['SECRET_KEY'], algorithms=["HS256"])
            
            # Check user type based on role in token
            if data.get('role') == 'admin':
                current_user = Admin.query.get(data['id'])
            else:
                current_user = Dosen.query.get(data['id'])
                
            if not current_user:
                return jsonify({'message': 'User tidak valid!'}), 401
                
        except Exception as e:
            print(f"Token validation error: {str(e)}")
            return jsonify({'message': 'Token tidak valid!'}), 401

        return f(current_user, *args, **kwargs)
    return decorated

# Universal login endpoint for both admin and dosen
@auth_bp.route('/login', methods=['POST', 'OPTIONS'])
def login():
    # Handle preflight request
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'}), 200
    
    try:
        auth = request.json
        if not auth:
            return jsonify({'message': 'Data tidak valid'}), 400
            
        email = auth.get('email')
        password = auth.get('password')

        if not email or not password:
            return jsonify({'message': 'Email dan password harus diisi'}), 400

        print(f"Login attempt for email: {email}")

        user = None
        role = None

        # First check in Admin table
        admin = Admin.query.filter_by(email=email).first()
        if admin:
            print(f"Admin found: {admin.username}")
            print(f"Stored password hash: {admin.password[:50]}...")
            
            # Check password
            password_valid = check_password_hash(admin.password, password)
            print(f"Admin password valid: {password_valid}")
            
            if password_valid:
                user = admin
                role = 'admin'
            else:
                print("Admin password check failed")
                return jsonify({'message': 'Email atau password salah'}), 401
        
        # If not found in Admin, check in Dosen table
        if not user:
            dosen = Dosen.query.filter_by(email=email).first()
            if dosen:
                print(f"Dosen found: {dosen.nama}")
                print(f"Stored password hash: {dosen.password[:50]}...")
                
                password_valid = check_password_hash(dosen.password, password)
                print(f"Dosen password valid: {password_valid}")
                
                if password_valid:
                    user = dosen
                    role = 'dosen'
                else:
                    print("Dosen password check failed")
                    return jsonify({'message': 'Email atau password salah'}), 401

        if not user:
            print("User not found in both tables")
            return jsonify({'message': 'Email atau password salah'}), 401

        # Generate token
        token = jwt.encode({
            'id': user.id,
            'role': role,
            'exp': datetime.now(timezone.utc) + timedelta(hours=2)
        }, current_app.config['SECRET_KEY'], algorithm="HS256")

        print(f"Login successful for user: {getattr(user, 'nama', getattr(user, 'username', 'Unknown'))}")

        # Return appropriate user data based on role
        if role == 'admin':
            user_data = {
                'id': user.id,
                'email': user.email,
                'username': user.username,
                'role': 'admin'  # Explicitly set role
            }
        else:
            user_data = {
                'id': user.id,
                'email': user.email,
                'nama': user.nama,
                'nidn': user.nidn,
                'role': 'dosen'  # Explicitly set role
            }

        return jsonify({
            'token': token,
            'user': user_data
        })

    except Exception as e:
        print(f"Login error: {str(e)}")
        return jsonify({'message': 'Terjadi kesalahan pada server'}), 500

# Register dosen
@auth_bp.route('/register', methods=['POST'])
def register():
    try:
        data = request.get_json()

        # Check if user already exists
        existing_user = Dosen.query.filter_by(email=data['email']).first()
        if existing_user:
            return jsonify({'message': 'Email sudah terdaftar'}), 400

        # Use consistent password hashing
        hashed_password = generate_password_hash(data['password'], method='pbkdf2:sha256')

        new_dosen = Dosen(
            nidn=data['nidn'],
            nama=data['nama'],
            email=data['email'],
            no_hp=data.get('no_hp'),
            password=hashed_password
        )

        db.session.add(new_dosen)
        db.session.commit()

        return jsonify({'message': 'Dosen berhasil didaftarkan'})

    except Exception as e:
        print(f"Registration error: {str(e)}")
        db.session.rollback()
        return jsonify({'message': 'Terjadi kesalahan saat mendaftarkan dosen'}), 500

# Password reset utility for admin users
@auth_bp.route('/admin/reset-password', methods=['POST'])
def admin_reset_password():
    """
    Reset admin password with new pbkdf2 hash
    """
    try:
        data = request.get_json()
        email = data.get('email')
        new_password = data.get('new_password')
        
        if not email or not new_password:
            return jsonify({'message': 'Email dan password baru harus diisi'}), 400
        
        admin = Admin.query.filter_by(email=email).first()
        if not admin:
            return jsonify({'message': 'Admin tidak ditemukan'}), 404
        
        # Generate new password hash using pbkdf2
        new_hash = generate_password_hash(new_password, method='pbkdf2:sha256')
        
        print(f"Resetting password for {admin.username}")
        print(f"Old hash: {admin.password[:50]}...")
        print(f"New hash: {new_hash[:50]}...")
        
        # Update password
        admin.password = new_hash
        db.session.commit()
        
        # Test the new password
        test_result = check_password_hash(admin.password, new_password)
        
        return jsonify({
            'message': 'Password admin berhasil direset',
            'email': admin.email,
            'username': admin.username,
            'password_test': test_result,
            'status': 'success' if test_result else 'failed'
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

# Get current user info
@auth_bp.route('/me', methods=['GET'])
@token_required
def get_current_user(current_user):
    """
    Get current authenticated user information
    """
    try:
        # Determine user type and return appropriate data
        if hasattr(current_user, 'username'):  # Admin
            user_data = {
                'id': current_user.id,
                'email': current_user.email,
                'username': current_user.username,
                'role': 'admin'
            }
        else:  # Dosen
            user_data = {
                'id': current_user.id,
                'email': current_user.email,
                'nama': current_user.nama,
                'nidn': current_user.nidn,
                'role': 'dosen'
            }
        
        return jsonify({
            'user': user_data,
            'message': 'User data retrieved successfully'
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# Logout endpoint (optional - mainly for client-side token clearing)
@auth_bp.route('/logout', methods=['POST'])
@token_required
def logout(current_user):
    """
    Logout endpoint - mainly for logging purposes
    """
    try:
        user_identifier = getattr(current_user, 'username', getattr(current_user, 'nama', 'Unknown'))
        print(f"User {user_identifier} logged out")
        
        return jsonify({'message': 'Logout berhasil'})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500