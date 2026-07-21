# import pickle
# import numpy as np

# # Load file nama.pkl
# with open("names.pkl", "rb") as f:
#     names = pickle.load(f)

# # Load file faces.pkl
# with open("faces.pkl", "rb") as f:
#     faces = pickle.load(f)

# print("Jumlah data nama   :", len(names))
# print("Jumlah data faces  :", len(faces))

# # Contoh tampilkan 5 data pertama
# for i in range(5):
#     print(f"Nama: {names[i]}")
#     print(f"Embedding shape: {np.array(faces[i]).shape}")
#     print(f"10 nilai pertama embedding: {faces[i][:10]}")
#     print("-" * 50)



# import pickle
# import numpy as np

# # Load file nama.pkl
# with open("names.pkl", "rb") as f:
#     names = pickle.load(f)

# # Load file faces.pkl
# with open("faces.pkl", "rb") as f:
#     faces = pickle.load(f)

# print("Jumlah data nama   :", len(names))
# print("Jumlah data faces  :", len(faces))

# # Tampilkan semua nilai embedding
# for i in range(len(names)):
#     print(f"Nama: {names[i]}")
#     print(f"Embedding shape: {np.array(faces[i]).shape}")
#     print(f"Semua nilai embedding: {faces[i]}")  # tampilkan full embedding
#     print("-" * 80)


# import pickle
# import numpy as np

# # Load file nama.pkl
# with open("names.pkl", "rb") as f:
#     names = pickle.load(f)

# # Load file faces.pkl
# with open("faces.pkl", "rb") as f:
#     faces = pickle.load(f)

# print("Jumlah data nama   :", len(names))
# print("Jumlah data faces  :", len(faces))

# # Tampilkan hanya 1 data pertama dengan 20 nilai embedding pertama
# print(f"Nama: {names[0]}")
# print(f"Embedding shape: {np.array(faces[0]).shape}")
# print(f"100 nilai pertama embedding: {faces[0][:100]}")



import pickle
import numpy as np

# Load file nama.pkl
with open("names.pkl", "rb") as f:
    names = pickle.load(f)

# Load file faces.pkl
with open("faces.pkl", "rb") as f:
    faces = pickle.load(f)

print("Jumlah data nama   :", len(names))
print("Jumlah data faces  :", len(faces))

# Tampilkan hanya 1 data pertama dengan 50 nilai embedding pertama
print(f"Nama: {names[0]}")
print(f"Embedding shape: {np.array(faces[0]).shape}")
print(f"100 nilai pertama embedding: {faces[0][:100]}")

print("-" * 80)

# Hitung total embedding
jumlah_gambar = len(faces)
panjang_embedding = len(faces[0])
total_nilai = jumlah_gambar * panjang_embedding

print("Jumlah gambar :", jumlah_gambar)
print("Panjang embedding per gambar :", panjang_embedding)
print("Total nilai embedding :", total_nilai)

