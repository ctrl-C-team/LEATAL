-- ============================================================================
-- LEATAL - DATABASE SCHEMA (PostgreSQL)
-- De tai: Website ho tro thuc hanh giao tiep tieng Anh truc tuyen
-- Can cu: Muc 6.1 & 6.2 - Bao cao giua ki (47 bang)
-- Quy uoc: Ten bang va cot dung snake_case khong dau de de truy van trong Python
-- ============================================================================

-- ============================================================================
-- PHAN 1: CAC BANG DANH MUC & QUAN TRI CO BAN
-- ============================================================================

-- 1. NHOM TUOI
CREATE TABLE IF NOT EXISTS nhom_tuoi (
    ma_nhom_tuoi VARCHAR(10) PRIMARY KEY,
    ten_nhom VARCHAR(20) NOT NULL UNIQUE,
    tu_tuoi SMALLINT NOT NULL CHECK (tu_tuoi >= 18),
    den_tuoi SMALLINT NULL CHECK (den_tuoi IS NULL OR den_tuoi >= tu_tuoi),
    trang_thai VARCHAR(10) NOT NULL DEFAULT 'Hiện' CHECK (trang_thai IN ('Ẩn', 'Hiện'))
);

-- 2. TRINH DO
CREATE TABLE IF NOT EXISTS trinh_do (
    ma_trinh_do CHAR(2) PRIMARY KEY,
    ten_trinh_do VARCHAR(50) NOT NULL UNIQUE,
    thu_tu SMALLINT NOT NULL UNIQUE,
    trang_thai VARCHAR(10) NOT NULL DEFAULT 'Hiện' CHECK (trang_thai IN ('Ẩn', 'Hiện'))
);

-- 3. MUC TIEU
CREATE TABLE IF NOT EXISTS muc_tieu (
    ma_muc_tieu VARCHAR(10) PRIMARY KEY,
    ten_muc_tieu VARCHAR(100) NOT NULL UNIQUE,
    trang_thai VARCHAR(10) NOT NULL DEFAULT 'Hiện' CHECK (trang_thai IN ('Ẩn', 'Hiện'))
);

-- 4. CHU DE
CREATE TABLE IF NOT EXISTS chu_de (
    ma_chu_de VARCHAR(10) PRIMARY KEY,
    ten_tieng_anh VARCHAR(100) NOT NULL,
    ten_tieng_viet VARCHAR(100) NOT NULL,
    ma_trinh_do_tu CHAR(2) NOT NULL REFERENCES trinh_do(ma_trinh_do),
    ma_trinh_do_den CHAR(2) NOT NULL REFERENCES trinh_do(ma_trinh_do),
    trang_thai VARCHAR(10) NOT NULL DEFAULT 'Hiện' CHECK (trang_thai IN ('Ẩn', 'Hiện'))
);

-- 5. CAU HOI MO DAU
CREATE TABLE IF NOT EXISTS cau_hoi_mo_dau (
    ma_cau_hoi BIGSERIAL PRIMARY KEY,
    ma_chu_de VARCHAR(10) NOT NULL REFERENCES chu_de(ma_chu_de),
    noi_dung VARCHAR(300) NOT NULL,
    thu_tu SMALLINT NOT NULL,
    UNIQUE (ma_chu_de, thu_tu)
);

-- 6. LY DO BAO CAO
CREATE TABLE IF NOT EXISTS ly_do_bao_cao (
    ma_ly_do VARCHAR(10) PRIMARY KEY,
    ten_ly_do VARCHAR(150) NOT NULL UNIQUE,
    muc_do VARCHAR(10) NOT NULL CHECK (muc_do IN ('Nhẹ', 'Nặng', 'Khẩn cấp')),
    trang_thai VARCHAR(10) NOT NULL DEFAULT 'Hiện' CHECK (trang_thai IN ('Ẩn', 'Hiện'))
);

-- 7. TU KHOA CAM
CREATE TABLE IF NOT EXISTS tu_khoa_cam (
    ma_tu_khoa BIGSERIAL PRIMARY KEY,
    tu_khoa VARCHAR(100) NOT NULL UNIQUE,
    trang_thai VARCHAR(10) NOT NULL DEFAULT 'Hiện' CHECK (trang_thai IN ('Ẩn', 'Hiện'))
);

-- 8. THAM SO
CREATE TABLE IF NOT EXISTS tham_so (
    ma_tham_so VARCHAR(50) PRIMARY KEY,
    gia_tri VARCHAR(100) NOT NULL,
    kieu_du_lieu VARCHAR(10) NOT NULL CHECK (kieu_du_lieu IN ('Số nguyên', 'Đúng/sai', 'Văn bản')),
    gia_tri_toi_thieu VARCHAR(20) NULL,
    gia_tri_toi_da VARCHAR(20) NULL,
    cho_phep_sua BOOLEAN NOT NULL DEFAULT TRUE,
    mo_ta VARCHAR(255) NOT NULL
);

-- 9. QUAN TRI VIEN (Tao truoc dieu_khoan vi dieu_khoan tham chieu toi bang nay)
CREATE TABLE IF NOT EXISTS quan_tri_vien (
    ma_quan_tri_vien BIGSERIAL PRIMARY KEY,
    email VARCHAR(255) NOT NULL UNIQUE,
    mat_khau_da_bam VARCHAR(255) NULL,
    ten_hien_thi VARCHAR(100) NOT NULL,
    la_super_admin BOOLEAN NOT NULL DEFAULT FALSE,
    trang_thai VARCHAR(15) NOT NULL DEFAULT 'Chờ kích hoạt' CHECK (trang_thai IN ('Chờ kích hoạt', 'Hoạt động', 'Khóa')),
    ngay_tao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 10. DIEU KHOAN
CREATE TABLE IF NOT EXISTS dieu_khoan (
    ma_dieu_khoan BIGSERIAL PRIMARY KEY,
    loai_van_ban VARCHAR(25) NOT NULL CHECK (loai_van_ban IN ('Điều khoản', 'Quyền riêng tư', 'Quy tắc cộng đồng')),
    phien_ban VARCHAR(10) NOT NULL,
    noi_dung TEXT NOT NULL,
    ngay_hieu_luc TIMESTAMP NULL,
    trang_thai VARCHAR(15) NOT NULL DEFAULT 'Nháp' CHECK (trang_thai IN ('Nháp', 'Hiệu lực', 'Hết hiệu lực')),
    ma_quan_tri_vien_tao BIGINT NOT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    ngay_tao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (loai_van_ban, phien_ban)
);

-- 11. NHOM THONG BAO
CREATE TABLE IF NOT EXISTS nhom_thong_bao (
    ma_nhom_thong_bao VARCHAR(20) PRIMARY KEY,
    ten_nhom VARCHAR(100) NOT NULL,
    bat_buoc BOOLEAN NOT NULL DEFAULT FALSE
);

-- 12. DANH MUC HUONG DAN
CREATE TABLE IF NOT EXISTS danh_muc_huong_dan (
    ma_danh_muc VARCHAR(10) PRIMARY KEY,
    ten_danh_muc VARCHAR(100) NOT NULL UNIQUE,
    thu_tu SMALLINT NOT NULL DEFAULT 10
);

-- ============================================================================
-- PHAN 2: NGUOI DUNG, HO SO, XAC THUC & CAI DAT
-- ============================================================================

-- 13. NGUOI DUNG
CREATE TABLE IF NOT EXISTS nguoi_dung (
    ma_nguoi_dung BIGSERIAL PRIMARY KEY,
    email VARCHAR(255) NOT NULL,
    email_chuan_hoa VARCHAR(255) NOT NULL UNIQUE,
    mat_khau_da_bam VARCHAR(255) NULL,
    ten_hien_thi VARCHAR(30) NULL,
    gioi_tinh VARCHAR(10) NULL CHECK (gioi_tinh IS NULL OR gioi_tinh IN ('Nam', 'Nữ', 'Khác')),
    ngay_sinh DATE NULL,
    ma_trinh_do CHAR(2) NULL REFERENCES trinh_do(ma_trinh_do),
    ma_muc_tieu VARCHAR(10) NULL REFERENCES muc_tieu(ma_muc_tieu),
    ma_quoc_gia CHAR(2) NULL,
    anh_dai_dien VARCHAR(255) NULL,
    gioi_thieu VARCHAR(300) NULL,
    ngon_ngu_giao_dien VARCHAR(15) NOT NULL DEFAULT 'Tiếng Việt' CHECK (ngon_ngu_giao_dien IN ('Tiếng Việt', 'Tiếng Anh')),
    trang_thai_tai_khoan VARCHAR(15) NOT NULL DEFAULT 'Chờ xác minh' CHECK (trang_thai_tai_khoan IN ('Chờ xác minh', 'Hoạt động', 'Chờ xóa', 'Đã ẩn danh')),
    ngay_tao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ngay_yeu_cau_xoa TIMESTAMP NULL
);

-- 14. DANH TINH NGOAI
CREATE TABLE IF NOT EXISTS danh_tinh_ngoai (
    nha_cung_cap VARCHAR(20) NOT NULL,
    ma_dinh_danh_google VARCHAR(100) NOT NULL,
    ma_nguoi_dung BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ngay_lien_ket TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (nha_cung_cap, ma_dinh_danh_google),
    UNIQUE (ma_nguoi_dung, nha_cung_cap)
);

-- 15. QUAN TAM
CREATE TABLE IF NOT EXISTS quan_tam (
    ma_nguoi_dung BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ma_chu_de VARCHAR(10) NOT NULL REFERENCES chu_de(ma_chu_de),
    muc_do_uu_tien SMALLINT NOT NULL DEFAULT 1 CHECK (muc_do_uu_tien >= 1),
    PRIMARY KEY (ma_nguoi_dung, ma_chu_de)
);

-- 16. CAI DAT RIENG TU
CREATE TABLE IF NOT EXISTS cai_dat_rieng_tu (
    ma_nguoi_dung BIGINT PRIMARY KEY REFERENCES nguoi_dung(ma_nguoi_dung),
    hien_anh_dai_dien BOOLEAN NOT NULL DEFAULT FALSE,
    hien_gioi_thieu BOOLEAN NOT NULL DEFAULT FALSE,
    hien_quoc_gia BOOLEAN NOT NULL DEFAULT FALSE,
    hien_nhom_tuoi BOOLEAN NOT NULL DEFAULT TRUE,
    hien_chu_de BOOLEAN NOT NULL DEFAULT TRUE,
    hien_trang_thai_truc_tuyen BOOLEAN NOT NULL DEFAULT FALSE
);

-- 17. CAI DAT THONG BAO
CREATE TABLE IF NOT EXISTS cai_dat_thong_bao (
    ma_nguoi_dung BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ma_nhom_thong_bao VARCHAR(20) NOT NULL REFERENCES nhom_thong_bao(ma_nhom_thong_bao),
    bat BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (ma_nguoi_dung, ma_nhom_thong_bao)
);

-- 18. TIEU CHI GHEP
CREATE TABLE IF NOT EXISTS tieu_chi_ghep (
    ma_nguoi_dung BIGINT PRIMARY KEY REFERENCES nguoi_dung(ma_nguoi_dung),
    ma_trinh_do_tu CHAR(2) NULL REFERENCES trinh_do(ma_trinh_do),
    ma_trinh_do_den CHAR(2) NULL REFERENCES trinh_do(ma_trinh_do),
    ma_quoc_gia CHAR(2) NULL
);

-- 19. TIEU CHI NHOM TUOI
CREATE TABLE IF NOT EXISTS tieu_chi_nhom_tuoi (
    ma_nguoi_dung BIGINT NOT NULL REFERENCES tieu_chi_ghep(ma_nguoi_dung),
    ma_nhom_tuoi VARCHAR(10) NOT NULL REFERENCES nhom_tuoi(ma_nhom_tuoi),
    PRIMARY KEY (ma_nguoi_dung, ma_nhom_tuoi)
);

-- 20. TIEU CHI CHU DE
CREATE TABLE IF NOT EXISTS tieu_chi_chu_de (
    ma_nguoi_dung BIGINT NOT NULL REFERENCES tieu_chi_ghep(ma_nguoi_dung),
    ma_chu_de VARCHAR(10) NOT NULL REFERENCES chu_de(ma_chu_de),
    PRIMARY KEY (ma_nguoi_dung, ma_chu_de)
);

-- 21. PHIEN DANG NHAP
CREATE TABLE IF NOT EXISTS phien_dang_nhap (
    ma_phien_dang_nhap BIGSERIAL PRIMARY KEY,
    ma_nguoi_dung BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ma_bam_ma_lam_moi CHAR(64) NOT NULL UNIQUE,
    loai_phien VARCHAR(10) NOT NULL DEFAULT 'Đầy đủ' CHECK (loai_phien IN ('Đầy đủ', 'Hạn chế')),
    dau_van_tay_thiet_bi CHAR(64) NOT NULL,
    dia_chi_ip VARCHAR(45) NOT NULL,
    trinh_duyet VARCHAR(150) NULL,
    ngay_tao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    het_han TIMESTAMP NOT NULL,
    thoi_diem_thu_hoi TIMESTAMP NULL
);

-- 22. MA XAC THUC
CREATE TABLE IF NOT EXISTS ma_xac_thuc (
    ma_xac_thuc BIGSERIAL PRIMARY KEY,
    ma_nguoi_dung BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    loai_xac_thuc VARCHAR(20) NOT NULL CHECK (loai_xac_thuc IN ('Xác minh email', 'Đặt lại mật khẩu', 'Liên kết Google', 'Đổi email')),
    ma_bam CHAR(64) NOT NULL,
    email_moi VARCHAR(255) NULL,
    het_han TIMESTAMP NOT NULL,
    so_lan_sai SMALLINT NOT NULL DEFAULT 0,
    thoi_diem_dung TIMESTAMP NULL,
    ngay_tao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 23. DONG Y
CREATE TABLE IF NOT EXISTS dong_y (
    ma_dong_y BIGSERIAL PRIMARY KEY,
    ma_nguoi_dung BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ma_dieu_khoan BIGINT NOT NULL REFERENCES dieu_khoan(ma_dieu_khoan),
    thoi_diem TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    dia_chi_ip VARCHAR(45) NOT NULL,
    UNIQUE (ma_nguoi_dung, ma_dieu_khoan)
);

-- ============================================================================
-- PHAN 3: KET BAN, HOI THOAI, PHIEN LUYEN TAP & CHAN
-- ============================================================================

-- 24. YEU CAU KET BAN
CREATE TABLE IF NOT EXISTS yeu_cau_ket_ban (
    ma_loi_moi BIGSERIAL PRIMARY KEY,
    ma_nguoi_gui BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ma_nguoi_nhan BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    loi_nhan_ngan VARCHAR(100) NULL,
    trang_thai VARCHAR(15) NOT NULL DEFAULT 'Chờ phản hồi' CHECK (trang_thai IN ('Chờ phản hồi', 'Chấp nhận', 'Từ chối', 'Thu hồi')),
    ngay_gui TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ngay_phan_hoi TIMESTAMP NULL,
    CHECK (ma_nguoi_gui <> ma_nguoi_nhan)
);

-- 25. BAN BE
CREATE TABLE IF NOT EXISTS ban_be (
    ma_quan_he BIGSERIAL PRIMARY KEY,
    ma_nguoi_dung_a BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ma_nguoi_dung_b BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ngay_ket_ban TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    trang_thai VARCHAR(15) NOT NULL DEFAULT 'Đang hoạt động' CHECK (trang_thai IN ('Đang hoạt động', 'Đã hủy')),
    ngay_huy TIMESTAMP NULL,
    UNIQUE (ma_nguoi_dung_a, ma_nguoi_dung_b),
    CHECK (ma_nguoi_dung_a < ma_nguoi_dung_b)
);

-- 26. CUOC TRO CHUYEN
CREATE TABLE IF NOT EXISTS cuoc_tro_chuyen (
    ma_cuoc_tro_chuyen BIGSERIAL PRIMARY KEY,
    ma_quan_he BIGINT NOT NULL UNIQUE REFERENCES ban_be(ma_quan_he),
    ngay_tao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 27. TIN NHAN
CREATE TABLE IF NOT EXISTS tin_nhan (
    ma_tin_nhan BIGSERIAL PRIMARY KEY,
    ma_cuoc_tro_chuyen BIGINT NOT NULL REFERENCES cuoc_tro_chuyen(ma_cuoc_tro_chuyen),
    ma_nguoi_gui BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    loai_tin_nhan VARCHAR(15) NOT NULL DEFAULT 'Văn bản' CHECK (loai_tin_nhan IN ('Văn bản', 'Ảnh', 'Âm thanh', 'Video', 'Tài liệu')),
    noi_dung TEXT NULL,
    duong_dan_tep VARCHAR(255) NULL,
    da_thu_hoi BOOLEAN NOT NULL DEFAULT FALSE,
    thoi_diem_xem TIMESTAMP NULL,
    ngay_gui TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 28. PHAN UNG
CREATE TABLE IF NOT EXISTS phan_ung (
    ma_tin_nhan BIGINT NOT NULL REFERENCES tin_nhan(ma_tin_nhan),
    ma_nguoi_dung BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    bieu_tuong_cam_xuc VARCHAR(16) NOT NULL,
    PRIMARY KEY (ma_tin_nhan, ma_nguoi_dung)
);

-- 29. PHIEN LUYEN TAP
CREATE TABLE IF NOT EXISTS phien_luyen_tap (
    ma_phien BIGSERIAL PRIMARY KEY,
    loai_phien VARCHAR(15) NOT NULL CHECK (loai_phien IN ('Ghép cặp', 'Gọi bạn bè')),
    ma_chu_de VARCHAR(10) NULL REFERENCES chu_de(ma_chu_de),
    thoi_diem_bat_dau TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    thoi_diem_ket_noi TIMESTAMP NULL,
    thoi_diem_ket_thuc TIMESTAMP NULL,
    ly_do_ket_thuc VARCHAR(20) NULL CHECK (ly_do_ket_thuc IS NULL OR ly_do_ket_thuc IN ('Next', 'Chặn', 'Kết thúc chủ động', 'Mất kết nối', 'Hết chuông', 'Từ chối', 'Hủy cuộc gọi')),
    ma_nguoi_ngat_truoc BIGINT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    trang_thai VARCHAR(20) NOT NULL DEFAULT 'Đang kết nối' CHECK (trang_thai IN ('Đang kết nối', 'Đổ chuông', 'Đang gọi', 'Đã kết thúc', 'Không kết nối')),
    CHECK (thoi_diem_ket_noi IS NULL OR thoi_diem_ket_noi >= thoi_diem_bat_dau),
    CHECK (thoi_diem_ket_thuc IS NULL OR thoi_diem_ket_thuc >= thoi_diem_bat_dau),
    CHECK (thoi_diem_ket_noi IS NULL OR thoi_diem_ket_thuc IS NULL OR thoi_diem_ket_thuc >= thoi_diem_ket_noi)
);

-- 30. THAM GIA
CREATE TABLE IF NOT EXISTS tham_gia (
    ma_phien BIGINT NOT NULL REFERENCES phien_luyen_tap(ma_phien),
    ma_nguoi_dung BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    vai_tro VARCHAR(15) NOT NULL CHECK (vai_tro IN ('Người gọi', 'Người nhận', 'Được ghép')),
    thoi_diem_vao TIMESTAMP NULL,
    thoi_diem_roi TIMESTAMP NULL,
    PRIMARY KEY (ma_phien, ma_nguoi_dung)
);

-- 31. CHAN
CREATE TABLE IF NOT EXISTS chan (
    ma_chan BIGSERIAL PRIMARY KEY,
    ma_nguoi_chan BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ma_nguoi_bi_chan BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ngay_chan TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ngay_bo_chan TIMESTAMP NULL,
    CHECK (ma_nguoi_chan <> ma_nguoi_bi_chan)
);

-- ============================================================================
-- PHAN 4: BAO CAO, KIEM DUYET, HO TRO & THONG BAO
-- ============================================================================

-- 32. BAO CAO VI PHAM
CREATE TABLE IF NOT EXISTS bao_cao_vi_pham (
    ma_bao_cao BIGSERIAL PRIMARY KEY,
    ma_nguoi_bao_cao BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ma_nguoi_bi_bao_cao BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ma_ly_do VARCHAR(10) NOT NULL REFERENCES ly_do_bao_cao(ma_ly_do),
    ma_phien BIGINT NULL REFERENCES phien_luyen_tap(ma_phien),
    ma_cuoc_tro_chuyen BIGINT NULL REFERENCES cuoc_tro_chuyen(ma_cuoc_tro_chuyen),
    ma_phien_dang_nhap BIGINT NOT NULL REFERENCES phien_dang_nhap(ma_phien_dang_nhap),
    mo_ta VARCHAR(500) NULL,
    trang_thai VARCHAR(15) NOT NULL DEFAULT 'Tiếp nhận' CHECK (trang_thai IN ('Tiếp nhận', 'Đang xem xét', 'Đã xử lý', 'Bác bỏ')),
    ma_quan_tri_vien_nhan BIGINT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    ngay_gui TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (ma_nguoi_bao_cao, ma_phien),
    CHECK ((ma_phien IS NOT NULL AND ma_cuoc_tro_chuyen IS NULL) OR (ma_phien IS NULL AND ma_cuoc_tro_chuyen IS NOT NULL))
);

-- 33. BANG CHUNG
CREATE TABLE IF NOT EXISTS bang_chung (
    ma_bang_chung BIGSERIAL PRIMARY KEY,
    ma_bao_cao BIGINT NOT NULL REFERENCES bao_cao_vi_pham(ma_bao_cao),
    loai_bang_chung VARCHAR(25) NOT NULL CHECK (loai_bang_chung IN ('Ảnh người dùng', 'Trích chat hệ thống', 'Hồ sơ chụp', 'Siêu dữ liệu phiên')),
    noi_dung TEXT NULL,
    duong_dan_tep VARCHAR(255) NULL,
    ma_bam CHAR(64) NOT NULL,
    ngay_tao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 34. NHAT KY KIEM DUYET
CREATE TABLE IF NOT EXISTS nhat_ky_kiem_duyet (
    ma_nhat_ky BIGSERIAL PRIMARY KEY,
    ma_bao_cao BIGINT NULL REFERENCES bao_cao_vi_pham(ma_bao_cao),
    ma_tai_khoan_bi_xu_ly BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ma_nguoi_xu_ly BIGINT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    bien_phap VARCHAR(30) NOT NULL CHECK (bien_phap IN ('Nhắc nhở', 'Cảnh cáo', 'Tạm khóa', 'Đề xuất khóa vĩnh viễn', 'Khóa vĩnh viễn', 'Hạn chế ghép', 'Mở khóa', 'Gỡ hạn chế', 'Bác báo cáo', 'Gỡ chế tài')),
    ngay_het_han TIMESTAMP NULL,
    ly_do VARCHAR(500) NOT NULL,
    ma_nhat_ky_lien_quan BIGINT NULL REFERENCES nhat_ky_kiem_duyet(ma_nhat_ky),
    ngay_xu_ly TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 35. PHIEU HO TRO (Tao truoc khieu_nai vi khieu_nai tham chieu toi bang nay)
CREATE TABLE IF NOT EXISTS phieu_ho_tro (
    ma_phieu BIGSERIAL PRIMARY KEY,
    ma_nguoi_dung BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    phan_loai VARCHAR(25) NOT NULL CHECK (phan_loai IN ('Hỗ trợ kỹ thuật', 'Thắc mắc tài khoản', 'Khiếu nại chế tài')),
    tieu_de VARCHAR(200) NOT NULL,
    trang_thai VARCHAR(25) NOT NULL DEFAULT 'Mới' CHECK (trang_thai IN ('Mới', 'Đang xử lý', 'Chờ người dùng', 'Chuyển kiểm duyệt', 'Đã đóng')),
    ma_quan_tri_vien_phu_trach BIGINT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    ngay_tao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ngay_dong TIMESTAMP NULL
);

-- 36. KHIEU NAI
CREATE TABLE IF NOT EXISTS khieu_nai (
    ma_khieu_nai BIGSERIAL PRIMARY KEY,
    ma_nhat_ky_bi_khieu_nai BIGINT NOT NULL REFERENCES nhat_ky_kiem_duyet(ma_nhat_ky),
    ma_phieu_ho_tro_chuyen_tu BIGINT NOT NULL UNIQUE REFERENCES phieu_ho_tro(ma_phieu),
    noi_dung VARCHAR(2000) NOT NULL,
    trang_thai VARCHAR(15) NOT NULL DEFAULT 'Chờ xử lý' CHECK (trang_thai IN ('Chờ xử lý', 'Đã xử lý')),
    ma_quan_tri_vien_xu_ly BIGINT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    quyet_dinh VARCHAR(15) NULL CHECK (quyet_dinh IS NULL OR quyet_dinh IN ('Giữ nguyên', 'Giảm nhẹ', 'Gỡ phạt')),
    ly_do_quyet_dinh VARCHAR(500) NULL,
    ngay_gui TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ngay_xu_ly TIMESTAMP NULL
);

-- 37. THONG BAO
CREATE TABLE IF NOT EXISTS thong_bao (
    ma_thong_bao BIGSERIAL PRIMARY KEY,
    ma_nguoi_dung BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ma_nhom_thong_bao VARCHAR(20) NOT NULL REFERENCES nhom_thong_bao(ma_nhom_thong_bao),
    noi_dung VARCHAR(500) NOT NULL,
    da_doc BOOLEAN NOT NULL DEFAULT FALSE,
    ngay_tao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 38. TRAO DOI PHIEU
CREATE TABLE IF NOT EXISTS trao_doi_phieu (
    ma_trao_doi BIGSERIAL PRIMARY KEY,
    ma_phieu BIGINT NOT NULL REFERENCES phieu_ho_tro(ma_phieu),
    ma_nguoi_dung BIGINT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    ma_quan_tri_vien BIGINT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    noi_dung VARCHAR(2000) NOT NULL,
    ngay_gui TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK ((ma_nguoi_dung IS NOT NULL AND ma_quan_tri_vien IS NULL) OR (ma_nguoi_dung IS NULL AND ma_quan_tri_vien IS NOT NULL))
);

-- 39. TEP DINH KEM
CREATE TABLE IF NOT EXISTS tep_dinh_kem (
    ma_tep BIGSERIAL PRIMARY KEY,
    ma_trao_doi BIGINT NULL REFERENCES trao_doi_phieu(ma_trao_doi),
    ma_khieu_nai BIGINT NULL REFERENCES khieu_nai(ma_khieu_nai),
    ten_tep VARCHAR(150) NOT NULL,
    duong_dan_tep VARCHAR(255) NOT NULL,
    loai_tep VARCHAR(10) NOT NULL,
    dung_luong_kb INT NOT NULL CHECK (dung_luong_kb > 0),
    CHECK ((ma_trao_doi IS NOT NULL AND ma_khieu_nai IS NULL) OR (ma_trao_doi IS NULL AND ma_khieu_nai IS NOT NULL))
);

-- 40. HUONG DAN
CREATE TABLE IF NOT EXISTS huong_dan (
    ma_huong_dan BIGSERIAL PRIMARY KEY,
    ma_danh_muc VARCHAR(10) NOT NULL REFERENCES danh_muc_huong_dan(ma_danh_muc),
    cau_hoi VARCHAR(300) NOT NULL,
    noi_dung_tra_loi TEXT NOT NULL,
    thu_tu_hien_thi SMALLINT NOT NULL DEFAULT 0,
    trang_thai VARCHAR(10) NOT NULL DEFAULT 'Hiện' CHECK (trang_thai IN ('Ẩn', 'Hiện')),
    ma_quan_tri_vien_cap_nhat BIGINT NOT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    ngay_cap_nhat TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================================
-- PHAN 5: PHAN QUYEN QUAN TRI, NHAT KY & THONG KE
-- ============================================================================

-- 41. PHAN HE QUAN TRI
CREATE TABLE IF NOT EXISTS phan_he_quan_tri (
    ma_phan_he VARCHAR(10) PRIMARY KEY,
    ten_phan_he VARCHAR(100) NOT NULL UNIQUE
);

-- 42. PHAN CONG
CREATE TABLE IF NOT EXISTS phan_cong (
    ma_phan_cong BIGSERIAL PRIMARY KEY,
    ma_quan_tri_vien BIGINT NOT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    ma_phan_he VARCHAR(10) NOT NULL REFERENCES phan_he_quan_tri(ma_phan_he),
    ma_quan_tri_vien_phan_cong BIGINT NOT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    ngay_phan_cong TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ngay_thu_hoi TIMESTAMP NULL,
    CHECK (ma_quan_tri_vien <> ma_quan_tri_vien_phan_cong)
);

-- 43. NHAT KY PHAN QUYEN
CREATE TABLE IF NOT EXISTS nhat_ky_phan_quyen (
    ma_nhat_ky BIGSERIAL PRIMARY KEY,
    ma_quan_tri_vien_thuc_hien BIGINT NOT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    ma_quan_tri_vien_dich BIGINT NOT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    loai_thao_tac VARCHAR(15) NOT NULL CHECK (loai_thao_tac IN ('Tạo mới', 'Cấp quyền', 'Thu hồi', 'Khóa', 'Mở khóa')),
    ma_phan_he VARCHAR(10) NULL REFERENCES phan_he_quan_tri(ma_phan_he),
    ngay_thuc_hien TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 44. PHIEN QUAN TRI
CREATE TABLE IF NOT EXISTS phien_quan_tri (
    ma_phien_quan_tri BIGSERIAL PRIMARY KEY,
    ma_quan_tri_vien BIGINT NOT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    ma_bam_phien CHAR(64) NOT NULL UNIQUE,
    dia_chi_ip VARCHAR(45) NOT NULL,
    ngay_tao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    hoat_dong_cuoi TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    thoi_diem_thu_hoi TIMESTAMP NULL
);

-- 45. NHAT KY TRUY CAP
CREATE TABLE IF NOT EXISTS nhat_ky_truy_cap (
    ma_nhat_ky BIGSERIAL PRIMARY KEY,
    ma_quan_tri_vien BIGINT NOT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    loai_doi_tuong VARCHAR(20) NOT NULL CHECK (loai_doi_tuong IN ('Báo cáo', 'Bằng chứng', 'Hồ sơ người dùng', 'Phiếu hỗ trợ', 'Khiếu nại')),
    ma_doi_tuong BIGINT NOT NULL,
    hanh_dong VARCHAR(15) NOT NULL DEFAULT 'Xem' CHECK (hanh_dong IN ('Xem', 'Tải xuống')),
    thoi_diem TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 46. NHAT KY CAU HINH
CREATE TABLE IF NOT EXISTS nhat_ky_cau_hinh (
    ma_nhat_ky BIGSERIAL PRIMARY KEY,
    ma_quan_tri_vien BIGINT NOT NULL REFERENCES quan_tri_vien(ma_quan_tri_vien),
    loai_doi_tuong VARCHAR(25) NOT NULL CHECK (loai_doi_tuong IN ('Tham số', 'Lý do báo cáo', 'Từ khóa cấm', 'Điều khoản', 'Chủ đề', 'Nhóm tuổi', 'Trình độ', 'Mục tiêu', 'Câu hỏi mở đầu')),
    ma_doi_tuong VARCHAR(50) NOT NULL,
    gia_tri_cu TEXT NULL,
    gia_tri_moi TEXT NULL,
    thoi_diem TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 47. SU KIEN THONG KE
CREATE TABLE IF NOT EXISTS su_kien_thong_ke (
    ma_su_kien BIGSERIAL PRIMARY KEY,
    ma_nguoi_dung BIGINT NOT NULL REFERENCES nguoi_dung(ma_nguoi_dung),
    loai_su_kien VARCHAR(30) NOT NULL,
    thoi_diem TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ma_su_kien_goc BIGINT NULL REFERENCES su_kien_thong_ke(ma_su_kien),
    phan_nhom VARCHAR(100) NULL,
    gia_tri DECIMAL(12, 2) NULL CHECK (gia_tri IS NULL OR gia_tri >= 0)
);

-- ============================================================================
-- PHAN 6: DU LIEU KHOI TAO MAC DINH (SEED DATA) DE TEST NGAY
-- ============================================================================

INSERT INTO trinh_do (ma_trinh_do, ten_trinh_do, thu_tu) VALUES
('A1', 'Beginner (A1)', 1),
('A2', 'Elementary (A2)', 2),
('B1', 'Intermediate (B1)', 3),
('B2', 'Upper Intermediate (B2)', 4),
('C1', 'Advanced (C1)', 5),
('C2', 'Proficient (C2)', 6)
ON CONFLICT DO NOTHING;

INSERT INTO nhom_tuoi (ma_nhom_tuoi, ten_nhom, tu_tuoi, den_tuoi) VALUES
('AGE-18-24', '18 - 24', 18, 24),
('AGE-25-34', '25 - 34', 25, 34),
('AGE-35-44', '35 - 44', 35, 44),
('AGE-45P', '45+', 45, NULL)
ON CONFLICT DO NOTHING;

INSERT INTO muc_tieu (ma_muc_tieu, ten_muc_tieu) VALUES
('GOAL-01', 'Giao tiếp hằng ngày'),
('GOAL-02', 'Công việc & Phỏng vấn'),
('GOAL-03', 'Thi chứng chỉ (IELTS/TOEIC)'),
('GOAL-04', 'Du học & Du lịch')
ON CONFLICT DO NOTHING;

INSERT INTO chu_de (ma_chu_de, ten_tieng_anh, ten_tieng_viet, ma_trinh_do_tu, ma_trinh_do_den) VALUES
('TOP-01', 'Daily Life & Hobbies', 'Đời sống & Sở thích', 'A1', 'C2'),
('TOP-02', 'Travel & Culture', 'Du lịch & Văn hóa', 'A2', 'C2'),
('TOP-03', 'Technology & AI', 'Công nghệ & AI', 'B1', 'C2'),
('TOP-04', 'Career & Work', 'Sự nghiệp & Công việc', 'B1', 'C2')
ON CONFLICT DO NOTHING;

INSERT INTO cau_hoi_mo_dau (ma_chu_de, noi_dung, thu_tu) VALUES
('TOP-01', 'What do you usually do to relax after a busy day?', 1),
('TOP-02', 'If you could travel anywhere tomorrow, where would you go?', 1),
('TOP-03', 'How has AI changed the way you study or work?', 1),
('TOP-04', 'What is one skill you want to improve for your future career?', 1)
ON CONFLICT DO NOTHING;

INSERT INTO nhom_thong_bao (ma_nhom_thong_bao, ten_nhom, bat_buoc) VALUES
('SECURITY', 'An toàn tài khoản', TRUE),
('CALL', 'Cuộc gọi & Ghép cặp', FALSE),
('FRIEND', 'Lời mời kết bạn', FALSE),
('MESSAGE', 'Tin nhắn bạn bè', FALSE),
('REPORT', 'Kết quả báo cáo & Hỗ trợ', FALSE)
ON CONFLICT DO NOTHING;

INSERT INTO phan_he_quan_tri (ma_phan_he, ten_phan_he) VALUES
('MOD-06', 'Kiểm duyệt báo cáo vi phạm'),
('MOD-07', 'Thống kê hoạt động hệ thống'),
('MOD-08', 'Tiếp nhận, xử lý yêu cầu hỗ trợ')
ON CONFLICT DO NOTHING;

INSERT INTO ly_do_bao_cao (ma_ly_do, ten_ly_do, muc_do) VALUES
('RPT-01', 'Ngôn từ thiếu chuẩn mực / Xúc phạm', 'Nặng'),
('RPT-02', 'Quấy rối hoặc nội dung nhạy cảm', 'Khẩn cấp'),
('RPT-03', 'Spam / Quảng cáo', 'Nhẹ')
ON CONFLICT DO NOTHING;

INSERT INTO tham_so (ma_tham_so, gia_tri, kieu_du_lieu, gia_tri_toi_thieu, gia_tri_toi_da, cho_phep_sua, mo_ta) VALUES
('MATCH_EXPAND_SECONDS', '60', 'Số nguyên', '30', '180', TRUE, 'Thời gian chờ trước khi đề xuất mở rộng tiêu chí (giây)'),
('RECONNECT_TIMEOUT_SECONDS', '15', 'Số nguyên', '5', '60', TRUE, 'Thời gian chờ tự động kết nối lại khi rớt mạng (giây)'),
('FRIEND_CALL_RING_SECONDS', '30', 'Số nguyên', '15', '60', TRUE, 'Thời gian đổ chuông tối đa khi gọi bạn bè (giây)'),
('ACCOUNT_DELETE_GRACE_DAYS', '90', 'Số nguyên', '30', '180', FALSE, 'Số ngày chờ trước khi ẩn danh tài khoản yêu cầu xóa')
ON CONFLICT DO NOTHING;
