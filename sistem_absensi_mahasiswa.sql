-- phpMyAdmin SQL Dump
-- version 5.2.2
-- https://www.phpmyadmin.net/
--
-- Host: localhost
-- Generation Time: Jul 20, 2025 at 04:18 PM
-- Server version: 8.4.3
-- PHP Version: 8.3.16

SET SQL_MODE = "NO_AUTO_VALUE_ON_ZERO";
START TRANSACTION;
SET time_zone = "+00:00";


/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8mb4 */;

--
-- Database: `sistem_absensi_mahasiswa`
--

DELIMITER $$
--
-- Procedures
--
CREATE DEFINER=`root`@`localhost` PROCEDURE `bulk_insert_users` (IN `total` INT)   BEGIN
  DECLARE i INT DEFAULT 1;
  WHILE i <= total DO
    INSERT INTO users
      (npm, nama, email, no_hp, semester, tahun_ajaran, selected_wajah_id)
    VALUES (
      -- NPM acak: 'NPM' + 7 digit angka
      CONCAT('NPM', LPAD(FLOOR(RAND()*9999999), 7, '0')),
      -- Nama: 'User_' + nomor urut
      CONCAT('User_', i),
      -- Email: 'user' + nomor urut + '@example.com'
      CONCAT('user', i, '@example.com'),
      -- No HP: '08' + 8 digit angka
      CONCAT('08', LPAD(FLOOR(RAND()*99999999), 8, '0')),
      -- Semester: integer 1–8
      FLOOR(RAND()*8) + 1,
      -- Tahun ajaran: rentang 2018/2019 hingga 2022/2023
      CONCAT(
        2018 + FLOOR(RAND()*5),
        '/',
        2019 + FLOOR(RAND()*5)
      ),
      -- selected_wajah_id: NULL (bisa diset random juga jika mau)
      NULL
    );
    SET i = i + 1;
  END WHILE;
END$$

DELIMITER ;

-- --------------------------------------------------------

--
-- Table structure for table `admin`
--

CREATE TABLE `admin` (
  `id` int NOT NULL,
  `username` varchar(50) NOT NULL,
  `password` varchar(255) NOT NULL,
  `email` varchar(100) NOT NULL,
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  `role` varchar(20) DEFAULT 'admin'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `admin`
--

INSERT INTO `admin` (`id`, `username`, `password`, `email`, `created_at`, `role`) VALUES
(1, 'ujang', 'scrypt:32768:8:1$G0lCAAPLbsWUJOc2$7a2cde406635967e2c37011ea7f6e574454d09cb1a5da1814c770582f430f00bd27f8f0e2af9bbdb14b2f9cc6c3065fbf535ddb6e08a457af60147c3905ab160', 'ujang@gmail.com', '2025-07-15 04:50:07', 'admin'),
(2, 'admin', 'scrypt:32768:8:1$KZ8IRNwTsoE9RDae$afa0fa519ef2ab772060408277aeb35ae12816bf4361c071132a12f7f749a241a118c1cd0af775ca625b713bbc1aea715396a9a09dfd2cdbb9588d8288b46b63', 'admin@gmail.com', '2025-07-15 14:33:43', 'admin');

-- --------------------------------------------------------

--
-- Table structure for table `dosen`
--

CREATE TABLE `dosen` (
  `id` int NOT NULL,
  `nidn` varchar(20) NOT NULL,
  `nama` varchar(100) NOT NULL,
  `email` varchar(100) NOT NULL,
  `no_hp` varchar(15) DEFAULT NULL,
  `password` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci NOT NULL,
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  `role` varchar(20) DEFAULT 'dosen'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `dosen`
--

INSERT INTO `dosen` (`id`, `nidn`, `nama`, `email`, `no_hp`, `password`, `created_at`, `role`) VALUES
(1, '55555', 'ridho', 'ridho@gmail.com', '083189766372999', 'scrypt:32768:8:1$xq7SZlI4EVFoB689$490b512149325f681a20c2fe216a2961150477ecd7f8beeb05bc3a5cdabf119760c53b6e98ba737ff28bf56327428faab5b9ff635f57544ce160adc45fecf8a7', '2025-07-15 08:48:13', 'dosen'),
(2, '08120801289', 'ahmad', 'ahmad@gmail.com', '0892781638713', 'pbkdf2:sha256:1000000$3R62gMLccr607Jg3$b2c4d7affa3997f9ba8af1272134ddcd310ddfc2bb61fcd510fab36f2a8e1170', '2025-07-15 08:54:15', 'dosen'),
(4, '190731907', 'Waryono kedua', 'waryono@gmail.com', '193790179301', 'pbkdf2:sha256:1000000$wHoW2C8TMpfMxJMj$d8e6a19b0faa11ef54124192ca9aeef45418fa4a257e18cd0d209c50da832693', '2025-07-16 15:44:49', 'dosen'),
(7, '20250707', 'Ayam Goreng', 'ayam@gmail.com', '089736323', 'pbkdf2:sha256:1000000$nhDyHU24eR10ZmQy$7c684bbff227c0afc5fbfa800ba3cc0cba97613826d38a3d0a15f1ec44be99ce', '2025-07-20 12:46:24', 'dosen');

-- --------------------------------------------------------

--
-- Table structure for table `kelas`
--

CREATE TABLE `kelas` (
  `id` int NOT NULL,
  `nama_kelas` varchar(20) NOT NULL,
  `semester` int NOT NULL,
  `tahun_ajaran` varchar(10) NOT NULL,
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `kelas`
--

INSERT INTO `kelas` (`id`, `nama_kelas`, `semester`, `tahun_ajaran`, `created_at`) VALUES
(1, 'IF20', 6, '2023/2024', '2025-07-18 10:42:56'),
(2, 'SB101', 8, '2027/2028', '2025-07-18 10:46:44'),
(5, 'HI01', 5, '2023/2024', '2025-07-20 12:59:34'),
(6, 'IPTEK', 5, '2025/2026', '2025-07-20 14:57:19'),
(7, 'Sports', 6, '2024/2025', '2025-07-20 15:04:40'),
(8, 'AR08', 8, '2024/2025', '2025-07-20 16:01:53'),
(9, 'Metlit', 8, '2024/2025', '2025-07-20 16:02:37');

-- --------------------------------------------------------

--
-- Table structure for table `kelas_mata_kuliah`
--

CREATE TABLE `kelas_mata_kuliah` (
  `id` int NOT NULL,
  `mata_kuliah_id` int NOT NULL,
  `kelas_id` int NOT NULL,
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `kelas_mata_kuliah`
--

INSERT INTO `kelas_mata_kuliah` (`id`, `mata_kuliah_id`, `kelas_id`, `created_at`) VALUES
(11, 3, 1, '2025-07-20 02:30:32'),
(14, 4, 1, '2025-07-20 04:53:18'),
(15, 4, 2, '2025-07-20 05:44:53'),
(18, 5, 1, '2025-07-20 13:29:47'),
(19, 6, 1, '2025-07-20 13:40:16'),
(20, 7, 6, '2025-07-20 14:59:08'),
(25, 9, 9, '2025-07-20 16:10:18'),
(26, 9, 8, '2025-07-20 16:10:21');

-- --------------------------------------------------------

--
-- Table structure for table `mahasiswa`
--

CREATE TABLE `mahasiswa` (
  `id` int NOT NULL,
  `npm` varchar(20) NOT NULL,
  `nama` varchar(100) NOT NULL,
  `email` varchar(100) DEFAULT NULL,
  `no_hp` varchar(15) DEFAULT NULL,
  `semester` int NOT NULL,
  `tahun_ajaran` varchar(10) NOT NULL,
  `selected_wajah_id` int DEFAULT NULL,
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `mahasiswa`
--

INSERT INTO `mahasiswa` (`id`, `npm`, `nama`, `email`, `no_hp`, `semester`, `tahun_ajaran`, `selected_wajah_id`, `created_at`) VALUES
(8, '20250303', 'Muhamad Adzriel', 'adzriel@gmail.com', '087868978', 6, '2024/2025', NULL, '2025-07-19 13:18:22'),
(11, '20221020066', 'Ferri Krisdiantoro', 'ferryk935@gmail.com', '083148555248', 6, '2024/2025', 12, '2025-07-20 01:12:46'),
(12, '20250606', 'Wahyudi', 'wahyudi@gmail.com', '0817381831', 6, '2024/2025', NULL, '2025-07-20 12:57:04'),
(13, '2025010001', 'Andi Saputra', 'andi1@example.com', '081234567801', 3, '2025/2026', NULL, '2025-07-20 14:56:50'),
(14, '2025010002', 'Budi Santoso', 'budi2@example.com', '081234567802', 5, '2024/2025', NULL, '2025-07-20 14:56:50'),
(15, '2025010003', 'Citra Dewi', 'citra3@example.com', '081234567803', 1, '2025/2026', NULL, '2025-07-20 14:56:50'),
(16, '2025010004', 'Dedi Hidayat', 'dedi4@example.com', '081234567804', 7, '2023/2024', NULL, '2025-07-20 14:56:50'),
(17, '2025010005', 'Eka Lestari', 'eka5@example.com', '081234567805', 2, '2025/2026', NULL, '2025-07-20 14:56:50'),
(18, '2025010006', 'Fajar Rahman', 'fajar6@example.com', '081234567806', 6, '2023/2024', NULL, '2025-07-20 14:56:50'),
(19, '2025010007', 'Gita Nur', 'gita7@example.com', '081234567807', 4, '2024/2025', NULL, '2025-07-20 14:56:50'),
(20, '2025010008', 'Hadi Wijaya', 'hadi8@example.com', '081234567808', 8, '2022/2023', NULL, '2025-07-20 14:56:50'),
(21, '2025010009', 'Intan Ayu', 'intan9@example.com', '081234567809', 5, '2023/2024', NULL, '2025-07-20 14:56:50'),
(22, '2025010010', 'Joko Prabowo', 'joko10@example.com', '081234567810', 1, '2025/2026', NULL, '2025-07-20 14:56:50'),
(23, '2025010011', 'Kiki Yuliana', 'kiki11@example.com', '081234567811', 2, '2024/2025', NULL, '2025-07-20 15:03:10'),
(24, '2025010012', 'Lukman Hakim', 'lukman12@example.com', '081234567812', 6, '2023/2024', NULL, '2025-07-20 15:03:10'),
(25, '2025010013', 'Maya Salsabila', 'maya13@example.com', '081234567813', 8, '2022/2023', NULL, '2025-07-20 15:03:10'),
(26, '2025010014', 'Niko Ardian', 'niko14@example.com', '081234567814', 3, '2025/2026', NULL, '2025-07-20 15:03:10'),
(27, '2025010015', 'Olivia Permata', 'olivia15@example.com', '081234567815', 1, '2024/2025', NULL, '2025-07-20 15:03:10'),
(28, '2025010016', 'Pandu Wicaksono', 'pandu16@example.com', '081234567816', 5, '2023/2024', NULL, '2025-07-20 15:03:10'),
(29, '2025010017', 'Qory Annisa', 'qory17@example.com', '081234567817', 7, '2022/2023', NULL, '2025-07-20 15:03:10'),
(30, '2025010018', 'Rizky Hendra', 'rizky18@example.com', '081234567818', 4, '2024/2025', NULL, '2025-07-20 15:03:10'),
(31, '2025010019', 'Sari Melati', 'sari19@example.com', '081234567819', 2, '2025/2026', NULL, '2025-07-20 15:03:10'),
(32, '2025010020', 'Taufik Akbar', 'taufik20@example.com', '081234567820', 6, '2023/2024', NULL, '2025-07-20 15:03:10'),
(33, '2025010021', 'Umi Latifah', 'umi21@example.com', '081234567821', 8, '2022/2023', NULL, '2025-07-20 15:03:10'),
(34, '2025010022', 'Vera Lestari', 'vera22@example.com', '081234567822', 3, '2025/2026', NULL, '2025-07-20 15:03:10'),
(35, '2025010023', 'Wawan Sutrisno', 'wawan23@example.com', '081234567823', 1, '2024/2025', NULL, '2025-07-20 15:03:10'),
(36, '2025010024', 'Xenia Kusuma', 'xenia24@example.com', '081234567824', 5, '2023/2024', NULL, '2025-07-20 15:03:10'),
(37, '2025010025', 'Yusuf Ibrahim', 'yusuf25@example.com', '081234567825', 7, '2022/2023', NULL, '2025-07-20 15:03:10'),
(38, '2025010026', 'Zahra Azzahra', 'zahra26@example.com', '081234567826', 4, '2024/2025', NULL, '2025-07-20 15:03:10'),
(39, '2025010027', 'Ahmad Fauzi', 'ahmad27@example.com', '081234567827', 2, '2025/2026', NULL, '2025-07-20 15:03:10'),
(40, '2025010028', 'Bella Arumsari', 'bella28@example.com', '081234567828', 6, '2023/2024', NULL, '2025-07-20 15:03:10'),
(41, '2025010029', 'Cahya Ramadhan', 'cahya29@example.com', '081234567829', 8, '2022/2023', NULL, '2025-07-20 15:03:10'),
(42, '2025010030', 'Diana Nurhaliza', 'diana30@example.com', '081234567830', 3, '2024/2025', NULL, '2025-07-20 15:03:10');

-- --------------------------------------------------------

--
-- Table structure for table `mahasiswa_kelas`
--

CREATE TABLE `mahasiswa_kelas` (
  `id` int NOT NULL,
  `mahasiswa_id` int NOT NULL,
  `kelas_id` int NOT NULL,
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `mahasiswa_kelas`
--

INSERT INTO `mahasiswa_kelas` (`id`, `mahasiswa_id`, `kelas_id`, `created_at`) VALUES
(7, 8, 2, '2025-07-19 13:19:43'),
(9, 11, 1, '2025-07-20 02:29:08'),
(11, 11, 6, '2025-07-20 14:57:28'),
(12, 13, 6, '2025-07-20 14:57:29'),
(13, 12, 6, '2025-07-20 14:57:30'),
(14, 15, 6, '2025-07-20 14:57:33'),
(15, 17, 6, '2025-07-20 14:57:34'),
(16, 19, 6, '2025-07-20 14:57:36'),
(17, 8, 6, '2025-07-20 14:57:39'),
(18, 14, 6, '2025-07-20 14:57:40'),
(19, 16, 6, '2025-07-20 14:57:41'),
(20, 18, 6, '2025-07-20 14:57:42'),
(21, 20, 6, '2025-07-20 14:57:43'),
(22, 21, 6, '2025-07-20 14:57:44'),
(23, 22, 6, '2025-07-20 14:57:46'),
(24, 11, 8, '2025-07-20 16:02:05'),
(25, 8, 8, '2025-07-20 16:02:08'),
(26, 12, 8, '2025-07-20 16:02:09'),
(27, 13, 8, '2025-07-20 16:02:10'),
(28, 14, 8, '2025-07-20 16:02:12'),
(29, 42, 9, '2025-07-20 16:02:52'),
(30, 41, 9, '2025-07-20 16:02:53'),
(31, 40, 9, '2025-07-20 16:02:53'),
(32, 39, 9, '2025-07-20 16:02:54'),
(33, 38, 9, '2025-07-20 16:02:54');

-- --------------------------------------------------------

--
-- Table structure for table `mata_kuliah`
--

CREATE TABLE `mata_kuliah` (
  `id` int NOT NULL,
  `kode` varchar(20) NOT NULL,
  `nama` varchar(100) NOT NULL,
  `sks` int NOT NULL,
  `dosen_id` int NOT NULL,
  `semester` int NOT NULL,
  `tahun_ajaran` varchar(10) NOT NULL,
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `mata_kuliah`
--

INSERT INTO `mata_kuliah` (`id`, `kode`, `nama`, `sks`, `dosen_id`, `semester`, `tahun_ajaran`, `created_at`) VALUES
(3, 'ML05', 'Machine Learning', 4, 2, 6, '2025/2026', '2025-07-19 13:56:57'),
(4, 'TIOOP05', 'Object Oriented Programming', 3, 2, 7, '2024/2025', '2025-07-20 04:53:09'),
(5, 'MP06', 'Mobile Programming', 4, 1, 6, '2024/2025', '2025-07-20 13:07:51'),
(6, 'CAL06', 'Calculus', 5, 2, 6, '2025/2026', '2025-07-20 13:40:03'),
(7, 'ST06', 'Statistik dan Probabilitas', 4, 1, 6, '2024/2025', '2025-07-20 14:58:28'),
(9, 'SA08', 'System Administration', 3, 1, 7, '2025/2026', '2025-07-20 16:05:45');

-- --------------------------------------------------------

--
-- Table structure for table `presensi`
--

CREATE TABLE `presensi` (
  `id` int NOT NULL,
  `mahasiswa_id` int NOT NULL,
  `kelas_id` int NOT NULL,
  `mata_kuliah_id` int NOT NULL,
  `tanggal` date NOT NULL,
  `hari` enum('Senin','Selasa','Rabu','Kamis','Jumat','Sabtu','Minggu') NOT NULL,
  `jadwal` enum('07:30-09:30','10:00-12:00','13:00-15:00','15:30-17:30') NOT NULL,
  `waktu_presensi` datetime DEFAULT NULL,
  `status_presensi` enum('Present','Not Present') NOT NULL DEFAULT 'Not Present',
  `status_kehadiran` enum('Hadir','Alpha','Izin','Sakit') NOT NULL DEFAULT 'Alpha'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `presensi`
--

INSERT INTO `presensi` (`id`, `mahasiswa_id`, `kelas_id`, `mata_kuliah_id`, `tanggal`, `hari`, `jadwal`, `waktu_presensi`, `status_presensi`, `status_kehadiran`) VALUES
(6, 11, 1, 3, '2025-07-20', 'Minggu', '10:00-12:00', '2025-07-20 10:30:19', 'Present', 'Hadir'),
(209, 11, 1, 4, '2025-07-21', 'Senin', '07:30-09:30', NULL, 'Not Present', 'Alpha'),
(211, 11, 1, 4, '2025-07-20', 'Minggu', '13:00-15:00', '2025-07-20 14:14:15', 'Present', 'Hadir'),
(214, 11, 1, 5, '2025-07-20', 'Minggu', '07:30-09:30', '2025-07-20 20:53:52', 'Present', 'Hadir'),
(225, 11, 1, 6, '2025-07-20', 'Minggu', '07:30-09:30', '2025-07-20 20:52:48', 'Present', 'Hadir'),
(240, 11, 6, 7, '2025-07-20', 'Minggu', '07:30-09:30', '2025-07-20 22:00:38', 'Present', 'Hadir'),
(241, 13, 6, 7, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(242, 12, 6, 7, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(243, 15, 6, 7, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(244, 17, 6, 7, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(245, 19, 6, 7, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(246, 8, 6, 7, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(247, 14, 6, 7, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(248, 16, 6, 7, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(249, 18, 6, 7, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(250, 20, 6, 7, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(251, 21, 6, 7, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(252, 22, 6, 7, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(253, 11, 8, 9, '2025-07-20', 'Minggu', '07:30-09:30', '2025-07-20 23:11:56', 'Present', 'Hadir'),
(254, 8, 8, 9, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(255, 12, 8, 9, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(256, 13, 8, 9, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(257, 14, 8, 9, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(258, 42, 9, 9, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(259, 41, 9, 9, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(260, 40, 9, 9, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(261, 39, 9, 9, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha'),
(262, 38, 9, 9, '2025-07-20', 'Minggu', '15:30-17:30', NULL, 'Not Present', 'Alpha');

-- --------------------------------------------------------

--
-- Table structure for table `wajah_mahasiswa`
--

CREATE TABLE `wajah_mahasiswa` (
  `id` int NOT NULL,
  `mahasiswa_id` int DEFAULT NULL,
  `foto_path` varchar(255) NOT NULL,
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `wajah_mahasiswa`
--

INSERT INTO `wajah_mahasiswa` (`id`, `mahasiswa_id`, `foto_path`, `created_at`) VALUES
(12, 11, 'uploads/faces/20221020066', '2025-07-20 08:59:33');

--
-- Indexes for dumped tables
--

--
-- Indexes for table `admin`
--
ALTER TABLE `admin`
  ADD PRIMARY KEY (`id`),
  ADD UNIQUE KEY `username` (`username`),
  ADD UNIQUE KEY `email` (`email`);

--
-- Indexes for table `dosen`
--
ALTER TABLE `dosen`
  ADD PRIMARY KEY (`id`),
  ADD UNIQUE KEY `nidn` (`nidn`),
  ADD UNIQUE KEY `email` (`email`);

--
-- Indexes for table `kelas`
--
ALTER TABLE `kelas`
  ADD PRIMARY KEY (`id`);

--
-- Indexes for table `kelas_mata_kuliah`
--
ALTER TABLE `kelas_mata_kuliah`
  ADD PRIMARY KEY (`id`),
  ADD KEY `mata_kuliah_id` (`mata_kuliah_id`),
  ADD KEY `kelas_id` (`kelas_id`);

--
-- Indexes for table `mahasiswa`
--
ALTER TABLE `mahasiswa`
  ADD PRIMARY KEY (`id`),
  ADD UNIQUE KEY `npm` (`npm`),
  ADD KEY `selected_wajah_id` (`selected_wajah_id`);

--
-- Indexes for table `mahasiswa_kelas`
--
ALTER TABLE `mahasiswa_kelas`
  ADD PRIMARY KEY (`id`),
  ADD KEY `kelas_id` (`kelas_id`),
  ADD KEY `mahasiswa_kelas_ibfk_1` (`mahasiswa_id`);

--
-- Indexes for table `mata_kuliah`
--
ALTER TABLE `mata_kuliah`
  ADD PRIMARY KEY (`id`),
  ADD KEY `dosen_id` (`dosen_id`);

--
-- Indexes for table `presensi`
--
ALTER TABLE `presensi`
  ADD PRIMARY KEY (`id`),
  ADD UNIQUE KEY `unique_attendance_per_day` (`mahasiswa_id`,`kelas_id`,`mata_kuliah_id`,`tanggal`),
  ADD KEY `kelas_id` (`kelas_id`),
  ADD KEY `mata_kuliah_id` (`mata_kuliah_id`);

--
-- Indexes for table `wajah_mahasiswa`
--
ALTER TABLE `wajah_mahasiswa`
  ADD PRIMARY KEY (`id`);

--
-- AUTO_INCREMENT for dumped tables
--

--
-- AUTO_INCREMENT for table `admin`
--
ALTER TABLE `admin`
  MODIFY `id` int NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=3;

--
-- AUTO_INCREMENT for table `dosen`
--
ALTER TABLE `dosen`
  MODIFY `id` int NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=8;

--
-- AUTO_INCREMENT for table `kelas`
--
ALTER TABLE `kelas`
  MODIFY `id` int NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=10;

--
-- AUTO_INCREMENT for table `kelas_mata_kuliah`
--
ALTER TABLE `kelas_mata_kuliah`
  MODIFY `id` int NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=27;

--
-- AUTO_INCREMENT for table `mahasiswa`
--
ALTER TABLE `mahasiswa`
  MODIFY `id` int NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=43;

--
-- AUTO_INCREMENT for table `mahasiswa_kelas`
--
ALTER TABLE `mahasiswa_kelas`
  MODIFY `id` int NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=34;

--
-- AUTO_INCREMENT for table `mata_kuliah`
--
ALTER TABLE `mata_kuliah`
  MODIFY `id` int NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=10;

--
-- AUTO_INCREMENT for table `presensi`
--
ALTER TABLE `presensi`
  MODIFY `id` int NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=263;

--
-- AUTO_INCREMENT for table `wajah_mahasiswa`
--
ALTER TABLE `wajah_mahasiswa`
  MODIFY `id` int NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=13;

--
-- Constraints for dumped tables
--

--
-- Constraints for table `kelas_mata_kuliah`
--
ALTER TABLE `kelas_mata_kuliah`
  ADD CONSTRAINT `fk_kmk_kelas` FOREIGN KEY (`kelas_id`) REFERENCES `kelas` (`id`) ON DELETE CASCADE ON UPDATE CASCADE,
  ADD CONSTRAINT `fk_kmk_mk` FOREIGN KEY (`mata_kuliah_id`) REFERENCES `mata_kuliah` (`id`) ON DELETE CASCADE ON UPDATE CASCADE;

--
-- Constraints for table `mahasiswa`
--
ALTER TABLE `mahasiswa`
  ADD CONSTRAINT `mahasiswa_ibfk_1` FOREIGN KEY (`selected_wajah_id`) REFERENCES `wajah_mahasiswa` (`id`);

--
-- Constraints for table `mahasiswa_kelas`
--
ALTER TABLE `mahasiswa_kelas`
  ADD CONSTRAINT `mahasiswa_kelas_ibfk_1` FOREIGN KEY (`mahasiswa_id`) REFERENCES `mahasiswa` (`id`) ON DELETE CASCADE,
  ADD CONSTRAINT `mahasiswa_kelas_ibfk_2` FOREIGN KEY (`kelas_id`) REFERENCES `kelas` (`id`);

--
-- Constraints for table `mata_kuliah`
--
ALTER TABLE `mata_kuliah`
  ADD CONSTRAINT `fk_dosen_mk` FOREIGN KEY (`dosen_id`) REFERENCES `dosen` (`id`) ON DELETE CASCADE ON UPDATE CASCADE;

--
-- Constraints for table `presensi`
--
ALTER TABLE `presensi`
  ADD CONSTRAINT `presensi_ibfk_1` FOREIGN KEY (`mahasiswa_id`) REFERENCES `mahasiswa` (`id`) ON DELETE CASCADE,
  ADD CONSTRAINT `presensi_ibfk_2` FOREIGN KEY (`kelas_id`) REFERENCES `kelas` (`id`) ON DELETE CASCADE,
  ADD CONSTRAINT `presensi_ibfk_3` FOREIGN KEY (`mata_kuliah_id`) REFERENCES `mata_kuliah` (`id`) ON DELETE CASCADE;
COMMIT;

/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
