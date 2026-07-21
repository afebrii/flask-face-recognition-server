from flask import Blueprint, request, jsonify, current_app
from werkzeug.security import check_password_hash
import jwt
from datetime import datetime, timedelta, timezone
from app.models.user_models import Admin

admin_auth_bp = Blueprint('admin_auth', __name__)

@admin_auth_bp.route('/admin/login', methods=['POST'])
def admin_login():
    data = request.get_json()
    if not data or not data.get('email') or not data.get('password'):
        return jsonify({'message': 'Email dan password wajib diisi'}), 400

    admin = Admin.query.filter_by(email=data.get('email')).first()

    if not admin or not check_password_hash(admin.password, data.get('password')):
        return jsonify({'message': 'Login gagal'}), 401

    token = jwt.encode({
        'id': admin.id,
        'exp': datetime.now(timezone.utc) + timedelta(hours=2)
    }, current_app.config['SECRET_KEY'], algorithm='HS256')

    return jsonify({'token': token})
