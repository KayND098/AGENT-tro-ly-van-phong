import React from 'react';

interface BrandLogoProps {
  size?: number;
}

/**
 * Logo chuẩn phong cách iOS 18:
 * - Squircle bo cong mượt kiểu Apple với gradient xanh nước biển trong trẻo (#2AA4FF -> #0B57B8)
 * - Biểu tượng đặc (solid white glyph) sắc nét kết hợp tài liệu văn phòng + ngôi sao AI 4 cánh
 */
export const BrandLogo: React.FC<BrandLogoProps> = ({ size = 34 }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 64 64"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    aria-hidden="true"
    style={{
      flexShrink: 0,
      display: 'block',
      borderRadius: `${Math.round(size * 0.23)}px`,
      boxShadow: '0 2px 8px rgba(11, 87, 184, 0.28)',
    }}
  >
    <defs>
      <linearGradient id="ios18-bg" x1="32" y1="0" x2="32" y2="64" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#35AEFF" />
        <stop offset="55%" stopColor="#1374E3" />
        <stop offset="100%" stopColor="#0A4FA8" />
      </linearGradient>
    </defs>
    <rect width="64" height="64" rx="15" fill="url(#ios18-bg)" />
    {/* Solid iOS 18 white document sheet */}
    <rect x="14" y="13" width="28" height="36" rx="6" fill="#FFFFFF" />
    {/* Crisp ocean-blue text lines carved inside */}
    <rect x="20" y="21" width="16" height="3.2" rx="1.6" fill="#1374E3" />
    <rect x="20" y="28.5" width="13" height="3.2" rx="1.6" fill="#5CAEF8" />
    <rect x="20" y="36" width="10" height="3.2" rx="1.6" fill="#8CC8FB" />
    {/* Solid 4-point iOS AI badge */}
    <circle cx="46" cy="43" r="11" fill="#0A4FA8" />
    <path
      d="M46 35.5C46.7 40 48.5 41.8 53 42.5C48.5 43.2 46.7 45 46 49.5C45.3 45 43.5 43.2 39 42.5C43.5 41.8 45.3 40 46 35.5Z"
      fill="#FFFFFF"
    />
  </svg>
);
