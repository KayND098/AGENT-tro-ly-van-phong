import React, { useState } from 'react';
import { BrandLogo } from './BrandLogo';

interface LoginPageProps {
  errorMessage?: string | null;
}

const WORKSPACE_OPTIONS = [
  { key: 'gmail_read', label: 'Đọc & tìm kiếm Gmail', defaultOn: true },
  { key: 'gmail_draft', label: 'Tạo thư nháp Gmail', defaultOn: true },
  { key: 'gmail_send', label: 'Gửi email qua Gmail (luôn hỏi xác nhận)', defaultOn: true },
  { key: 'calendar', label: 'Google Calendar (Xem & tạo lịch)', defaultOn: true },
  { key: 'sheets', label: 'Google Sheets (Đọc & chỉnh sửa bảng tính)', defaultOn: true },
  { key: 'drive', label: 'Google Drive (Tìm & đọc nội dung Docs / Sheets)', defaultOn: true },
];

export const LoginPage: React.FC<LoginPageProps> = ({ errorMessage }) => {
  const [selected, setSelected] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(WORKSPACE_OPTIONS.map((o) => [o.key, o.defaultOn]))
  );

  const toggleOption = (key: string) => {
    setSelected((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const allSelected = WORKSPACE_OPTIONS.every((o) => selected[o.key]);
  const toggleAll = () => {
    const next = !allSelected;
    setSelected(Object.fromEntries(WORKSPACE_OPTIONS.map((o) => [o.key, next])));
  };

  const handleLogin = () => {
    const activeKeys = WORKSPACE_OPTIONS.filter((o) => selected[o.key]).map((o) => o.key);
    const query = activeKeys.length > 0 ? `?services=${encodeURIComponent(activeKeys.join(','))}` : '';
    window.location.href = `/auth/google/login${query}`;
  };

  return (
    <div style={{
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      minHeight: '100vh',
      backgroundColor: 'var(--md-surface-container-low)',
      padding: '24px',
    }}>
      <div style={{
        maxWidth: '460px',
        width: '100%',
        backgroundColor: 'var(--md-surface)',
        borderRadius: 'var(--radius-xl)',
        padding: '32px 28px',
        boxShadow: 'var(--elevation-2)',
        border: '1px solid var(--md-outline-variant)',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
      }}>
        {/* Logo */}
        <div style={{ marginBottom: '16px' }}>
          <BrandLogo size={54} />
        </div>

        <h1 style={{
          fontSize: '22px',
          fontWeight: 600,
          color: 'var(--md-on-surface)',
          margin: '0 0 6px 0',
          letterSpacing: '-0.2px',
          textAlign: 'center',
        }}>
          Trợ lý Văn phòng AI
        </h1>

        <p style={{
          fontSize: '13.5px',
          color: 'var(--md-on-surface-variant)',
          margin: '0 0 20px 0',
          lineHeight: '1.5',
          textAlign: 'center',
        }}>
          Chọn các dịch vụ Google Workspace bạn muốn kết nối ngay khi đăng nhập
        </p>

        {errorMessage && (
          <div style={{
            width: '100%',
            backgroundColor: 'var(--md-error-container)',
            color: 'var(--md-on-error-container)',
            borderRadius: 'var(--radius-sm)',
            padding: '10px 12px',
            fontSize: '13px',
            marginBottom: '16px',
            textAlign: 'left',
          }}>
            {errorMessage}
          </div>
        )}

        {/* Checklist chọn dịch vụ kết nối */}
        <div style={{
          width: '100%',
          backgroundColor: 'var(--md-surface-container-low)',
          border: '1px solid var(--md-outline-variant)',
          borderRadius: 'var(--radius-md)',
          padding: '12px 14px',
          marginBottom: '20px',
          display: 'flex',
          flexDirection: 'column',
          gap: '8px',
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
            <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--md-on-surface-variant)', textTransform: 'uppercase', letterSpacing: '0.3px' }}>
              Quyền kết nối tùy chọn
            </span>
            <button
              type="button"
              onClick={toggleAll}
              style={{ fontSize: '12px', fontWeight: 500, color: 'var(--md-primary)', cursor: 'pointer' }}
            >
              {allSelected ? 'Bỏ chọn tất cả' : 'Chọn tất cả'}
            </button>
          </div>
          {WORKSPACE_OPTIONS.map((opt) => (
            <label
              key={opt.key}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '10px',
                fontSize: '13.5px',
                color: 'var(--md-on-surface)',
                cursor: 'pointer',
                userSelect: 'none',
              }}
            >
              <input
                type="checkbox"
                checked={Boolean(selected[opt.key])}
                onChange={() => toggleOption(opt.key)}
                style={{ width: '16px', height: '16px', accentColor: 'var(--md-primary)', cursor: 'pointer' }}
              />
              <span>{opt.label}</span>
            </label>
          ))}
        </div>

        {/* Nút Đăng nhập bằng Google */}
        <button
          onClick={handleLogin}
          style={{
            width: '100%',
            height: '44px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '10px',
            backgroundColor: 'var(--md-primary)',
            border: 'none',
            borderRadius: 'var(--radius-md)',
            fontSize: '14px',
            fontWeight: 600,
            color: 'var(--md-on-primary)',
            cursor: 'pointer',
            transition: 'opacity var(--transition-fast)',
            boxShadow: 'var(--elevation-1)',
          }}
          onMouseEnter={(e) => { e.currentTarget.style.opacity = '0.92'; }}
          onMouseLeave={(e) => { e.currentTarget.style.opacity = '1'; }}
        >
          <svg width="18" height="18" viewBox="0 0 18 18" style={{ backgroundColor: '#fff', borderRadius: '50%', padding: '2px' }}>
            <path fill="#4285F4" d="M17.64 9.2c0-.637-.057-1.251-.164-1.84H9v3.481h4.844c-.209 1.125-.843 2.078-1.796 2.717v2.258h2.908c1.702-1.567 2.684-3.874 2.684-6.616z"/>
            <path fill="#34A853" d="M9 18c2.43 0 4.467-.806 5.956-2.184l-2.908-2.258c-.806.54-1.837.86-3.048.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332C2.438 15.983 5.482 18 9 18z"/>
            <path fill="#FBBC05" d="M3.964 10.707c-.18-.54-.282-1.117-.282-1.707s.102-1.167.282-1.707V4.961H.957C.347 6.173 0 7.548 0 9s.347 2.827.957 4.039l3.007-2.332z"/>
            <path fill="#EA4335" d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0 5.482 0 2.438 2.017.957 4.961L3.964 7.293C4.672 5.166 6.656 3.58 9 3.58z"/>
          </svg>
          Đăng nhập & kết nối Google
        </button>

        <p style={{
          fontSize: '12px',
          color: 'var(--md-on-surface-variant)',
          marginTop: '16px',
          marginBottom: '0',
          textAlign: 'center',
        }}>
          Bạn vẫn có thể bật thêm hoặc ngắt kết nối bất kỳ lúc nào trong mục Cài đặt
        </p>
      </div>
    </div>
  );
};
