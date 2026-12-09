# GISCAD website

Trang giới thiệu dự án được phát triển bởi Long Ngo trong hệ sinh thái Base27-CVNSS.

- URL dự kiến: https://base27-cvnss.github.io/GISCAD/
- Source: `site/index.html` (HTML/CSS tĩnh, không gọi dịch vụ ngoài)
- Workflow: `.github/workflows/pages.yml`
- GitHub Pages: tại **Settings → Pages → Build and deployment → Source**, chọn **GitHub Actions**.
- Mỗi commit có thay đổi trong `site/**` trên `main` sẽ kích hoạt deploy.

Ghi chú: GISCAD là fork kế thừa OmniCAD-Skill; không thay đổi giấy phép hoặc ghi nhận tác giả gốc. Các tính năng chuyển đổi DGN V8 và biểu mẫu địa chính chính thức chưa được xem là hoàn thiện.
