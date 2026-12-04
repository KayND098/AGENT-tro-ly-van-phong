import { User } from '../types';
import { UserMenu } from './UserMenu';
import { AppIcon } from './AppIcon';
import { BrandLogo } from './BrandLogo';

interface TopBarProps {
  onToggleSidebar: () => void;
  theme: 'light' | 'dark';
  onToggleTheme: () => void;
  user?: User | null;
  searchQuery?: string;
  onSearchChange?: (q: string) => void;
  onLogout?: () => void;
  onConnectGmail?: () => void;
  onDisconnectGmail?: () => void;
}

export const TopBar = ({
  onToggleSidebar,
  theme,
  onToggleTheme,
  user,
  searchQuery = '',
  onSearchChange,
  onLogout,
  onConnectGmail,
  onDisconnectGmail,
}: TopBarProps) => {
  return (
    <header style={{
      height: '58px',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      padding: '0 16px',
      backgroundColor: 'var(--md-surface)',
      backdropFilter: 'blur(18px) saturate(180%)',
      WebkitBackdropFilter: 'blur(18px) saturate(180%)',
      borderBottom: '1px solid var(--md-outline-variant)',
      zIndex: 50,
      position: 'relative',
    }}>
      {/* Left section: Hamburger & Logo */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
        <button
          onClick={onToggleSidebar}
          aria-label="Thu gọn hoặc mở menu"
          style={{
            width: '40px',
            height: '40px',
            borderRadius: 'var(--radius-full)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color: 'var(--md-on-surface-variant)',
            transition: 'background var(--transition-fast)',
            border: 'none',
            background: 'transparent',
            cursor: 'pointer',
          }}
          onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = 'var(--md-surface-container-high)')}
          onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = 'transparent')}
        >
          <AppIcon name="menu" size={20} />
        </button>

        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', userSelect: 'none' }}>
          <BrandLogo size={34} />
          <span style={{
            fontSize: '16px',
            fontWeight: 600,
            color: 'var(--md-on-surface)',
            letterSpacing: '-0.2px',
          }}>
            Trợ lý Văn phòng
          </span>
        </div>
      </div>

      {/* Middle section: Minimalist formal search box */}
      <div style={{
        flex: 1,
        maxWidth: '520px',
        margin: '0 24px',
        display: 'flex',
        alignItems: 'center',
        backgroundColor: 'var(--md-surface-container-low)',
        borderRadius: 'var(--radius-md)',
        padding: '0 14px',
        height: '40px',
        border: '1px solid var(--md-outline-variant)',
        transition: 'all var(--transition-fast)',
      }}>
        <AppIcon name="search" size={17} style={{ color: 'var(--md-on-surface-variant)', marginRight: '10px' }} />
        <input
          type="text"
          value={searchQuery}
          onChange={(e) => onSearchChange?.(e.target.value)}
          placeholder="Tìm kiếm trong cuộc trò chuyện, thẻ chờ hoặc nhật ký..."
          aria-label="Tìm kiếm trong cuộc trò chuyện"
          style={{
            flex: 1,
            border: 'none',
            background: 'transparent',
            outline: 'none',
            fontSize: '13.5px',
            color: 'var(--md-on-surface)',
          }}
        />
        {searchQuery && (
          <button
            type="button"
            onClick={() => onSearchChange?.('')}
            aria-label="Xóa từ khóa tìm kiếm"
            style={{
              width: '26px',
              height: '26px',
              borderRadius: 'var(--radius-full)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: 'var(--md-on-surface-variant)',
            }}
          >
            <AppIcon name="close" size={15} />
          </button>
        )}
      </div>

      {/* Right section: Dark mode toggle & Avatar */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', position: 'relative' }}>
        <button
          onClick={onToggleTheme}
          aria-label={theme === 'dark' ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'}
          title={theme === 'dark' ? 'Giao diện sáng' : 'Giao diện tối'}
          style={{
            width: '38px',
            height: '38px',
            borderRadius: 'var(--radius-md)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color: 'var(--md-on-surface-variant)',
            transition: 'background var(--transition-fast)',
            border: 'none',
            background: 'transparent',
            cursor: 'pointer',
          }}
          onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = 'var(--md-surface-container)')}
          onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = 'transparent')}
        >
          <AppIcon name={theme === 'dark' ? 'sun' : 'moon'} size={18} />
        </button>

        {/* User Avatar with Dropdown */}
        <UserMenu
          user={user ?? null}
          onLogout={onLogout}
          onConnectGmail={onConnectGmail}
          onDisconnectGmail={onDisconnectGmail}
        />
      </div>
    </header>
  );
};
