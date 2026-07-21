# hash_password.py
from werkzeug.security import generate_password_hash

password = input("Masukkan password: ")
print("Hash:", generate_password_hash(password))