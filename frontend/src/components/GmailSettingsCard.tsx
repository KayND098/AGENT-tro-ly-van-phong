import { useState, useEffect } from 'react';
import { User } from '../types';

interface GmailSettingsCardProps {
  user: User | null;
  onConnectGmail: () => void;
  onDisconnectGmail: () => Promise<void>;
  onEnableSend?: () => void;
}

export const GmailSettingsCard = ({
  user,
  onConnectGmail,
  onDisconnectGmail,
  onEnableSend,
}: GmailSettingsCardProps) => {
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);

  const isDemo = Boolean(user?.demo_mode);
  const gmailStatus = user?.gmail?.status ?? (user?.gmail_connected ? 'connected' : 'not_connected');
  const gmailEmail = user?.gmail?.email || user?.email;
  const canSend = Boolean(user?.gmail?.can_send);

  useEffect(() => {
    if (!confirmOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !disconnecting) setConfirmOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [confirmOpen, disconnecting]);

  const handleConfirmDisconnect = async () => {
    setDisconnecting(true);
    try {
      await onDisconnectGmail();
      setConfirmOpen(false);
    } finally {
      setDisconnecting(false);
    }
  };

  return (
    <section
      aria-label="Tài khoản Gmail"
      style={{
        maxWidth: '640px',
        width: '100%',
        margin: '0 auto',
        backgroundColor: 'var(--md-surface)',
        border: '1px solid var(--md-outline-variant)',
        borderRadius: 'var(--radius-lg)',
        padding: '24px',
        boxShadow: 'var(--elevation-1)',
        opacity: isDemo ? 0.78 : 1,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '16px' }}>
        <div style={{
          width: '40px',
          height: '40px',
          borderRadius: 'var(--radius-md)',
          backgroundColor: 'var(--md-primary-container)',
          color: 'var(--md-on-primary-container)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
        }}>
          <span className="material-symbols-outlined">mail</span>
        </div>
        <div>
          <h3 style={{ margin: 0, fontSize: '18px', fontWeight: 600, color: 'var(--md-on-surface)' }}>
            Tài khoản Gmail
          </h3>
          <p style={{ margin: '2px 0 0 0', fontSize: '13px', color: 'var(--md-on-surface-variant)' }}>
            Quản lý kết nối đọc hộp thư cá nhân của bạn
          </p>
        </div>
      </div>

      {/* Trạng thái */}
      {isDemo ? (
        <div style={{
          padding: '12px 16px',
          borderRadius: 'var(--radius-md)',
          backgroundColor: 'var(--md-surface-container)',
          color: 'var(--md-on-surface-variant)',
          fontSize: '14px',
          display: 'flex',
          alignItems: 'center',
          gap: '10px',
        }}>
          <span className="material-symbols-outlined" style={{ fontSize: '20px' }}>block</span>
          <span>Chế độ demo: không kết nối Gmail</span>
        </div>
      ) : gmailStatus === 'connected' ? (
        <div style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
          padding: '14px 16px',
          borderRadius: 'var(--radius-md)',
          backgroundColor: 'var(--md-surface-container-low)',
          border: '1px solid var(--md-outline-variant)',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
            <span className="material-symbols-outlined" style={{ color: '#1e8e3e', fontSize: '22px' }}>
              check_circle
            </span>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: '14px', fontWeight: 600, color: 'var(--md-on-surface)' }}>
                Đã kết nối Gmail
              </div>
              <div style={{ fontSize: '13px', color: 'var(--md-on-surface-variant)', wordBreak: 'break-all' }}>
                {gmailEmail}
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setConfirmOpen(true)}
            aria-label="Ngắt kết nối Gmail"
            style={{
              padding: '8px 18px',
              borderRadius: 'var(--radius-full)',
              border: '1px solid var(--md-outline)',
              backgroundColor: 'transparent',
              color: 'var(--md-error)',
              fontSize: '13.5px',
              fontWeight: 500,
              cursor: 'pointer',
            }}
          >
            Ngắt kết nối
          </button>
        </div>
      ) : gmailStatus === 'expired' ? (
        <div style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
          padding: '14px 16px',
          borderRadius: 'var(--radius-md)',
          backgroundColor: 'var(--md-error-container)',
          color: 'var(--md-on-error-container)',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flex: '1 1 240px' }}>
            <span className="material-symbols-outlined" style={{ fontSize: '22px' }}>warning</span>
            <span style={{ fontSize: '13.5px', fontWeight: 500 }}>
              Kết nối Gmail đã hết hạn hoặc bị thu hồi. Vui lòng kết nối lại.
            </span>
          </div>
          <button
            type="button"
            onClick={onConnectGmail}
            aria-label="Kết nối lại Gmail"
            style={{
              padding: '8px 20px',
              borderRadius: 'var(--radius-full)',
              border: 'none',
              backgroundColor: 'var(--md-primary)',
              color: 'var(--md-on-primary)',
              fontSize: '13.5px',
              fontWeight: 500,
              cursor: 'pointer',
            }}
          >
            Kết nối lại
          </button>
        </div>
      ) : (
        <div style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
          padding: '14px 16px',
          borderRadius: 'var(--radius-md)',
          backgroundColor: 'var(--md-surface-container-low)',
          border: '1px solid var(--md-outline-variant)',
        }}>
          <span style={{ fontSize: '14px', color: 'var(--md-on-surface-variant)' }}>
            Chưa kết nối tài khoản Gmail
          </span>
          <button
            type="button"
            onClick={onConnectGmail}
            aria-label="Kết nối Gmail"
            style={{
              padding: '8px 20px',
              borderRadius: 'var(--radius-full)',
              border: 'none',
              backgroundColor: 'var(--md-primary)',
              color: 'var(--md-on-primary)',
              fontSize: '13.5px',
              fontWeight: 500,
              cursor: 'pointer',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <span className="material-symbols-outlined" style={{ fontSize: '18px' }}>link</span>
            <span>Kết nối Gmail</span>
          </button>
        </div>
      )}

      {/* Quyền gửi email */}
      <div style={{
        marginTop: '12px',
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: '12px',
        padding: '14px 16px',
        borderRadius: 'var(--radius-md)',
        backgroundColor: 'var(--md-surface-container-low)',
        border: '1px solid var(--md-outline-variant)',
        opacity: isDemo ? 0.65 : 1,
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
          <span
            className="material-symbols-outlined"
            style={{ color: isDemo ? 'var(--md-on-surface-variant)' : canSend ? '#1e8e3e' : 'var(--md-on-surface-variant)', fontSize: '20px' }}
          >
            {canSend && !isDemo ? 'send' : 'mail_lock'}
          </span>
          <div>
            <div style={{ fontSize: '14px', fontWeight: 600, color: 'var(--md-on-surface)' }}>
              Quyền gửi email
            </div>
            <div style={{ fontSize: '12.5px', color: 'var(--md-on-surface-variant)' }}>
              {isDemo ? 'Vô hiệu trong chế độ demo' : canSend ? 'Đã cho phép gửi' : 'Chưa cấp quyền gửi email'}
            </div>
          </div>
        </div>
        {!isDemo && !canSend && (
          <button
            type="button"
            onClick={() => onEnableSend?.()}
            aria-label="Cho phép gửi email"
            style={{
              padding: '8px 18px',
              borderRadius: 'var(--radius-full)',
              border: '1px solid var(--md-primary)',
              backgroundColor: 'transparent',
              color: 'var(--md-primary)',
              fontSize: '13.5px',
              fontWeight: 500,
              cursor: 'pointer',
            }}
          >
            Cho phép gửi email
          </button>
        )}
      </div>

      {/* Chú thích */}
      <p style={{
        margin: '14px 0 0 0',
        fontSize: '12.5px',
        lineHeight: 1.5,
        color: 'var(--md-on-surface-variant)',
      }}>
        Chỉ gửi khi bạn bấm Duyệt. Thư gửi từ chính Gmail của bạn. Bạn có thể ngắt kết nối bất cứ lúc nào.
      </p>

      {/* Hộp thoại xác nhận ngắt kết nối */}
      {confirmOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Xác nhận ngắt kết nối Gmail"
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 200,
            backgroundColor: 'rgba(0, 0, 0, 0.45)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '16px',
          }}
        >
          <div style={{
            width: '100%',
            maxWidth: '400px',
            backgroundColor: 'var(--md-surface)',
            borderRadius: 'var(--radius-xl)',
            padding: '24px',
            boxShadow: 'var(--elevation-3)',
            border: '1px solid var(--md-outline-variant)',
          }}>
            <h4 style={{ margin: '0 0 8px 0', fontSize: '18px', fontWeight: 600, color: 'var(--md-on-surface)' }}>
              Ngắt kết nối Gmail?
            </h4>
            <p style={{ margin: '0 0 20px 0', fontSize: '14px', lineHeight: 1.5, color: 'var(--md-on-surface-variant)' }}>
              Trợ lý sẽ không thể đọc email của bạn cho đến khi bạn kết nối lại.
            </p>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px' }}>
              <button
                type="button"
                disabled={disconnecting}
                onClick={() => setConfirmOpen(false)}
                aria-label="Hủy ngắt kết nối"
                style={{
                  padding: '8px 18px',
                  borderRadius: 'var(--radius-full)',
                  border: '1px solid var(--md-outline)',
                  backgroundColor: 'transparent',
                  color: 'var(--md-on-surface)',
                  fontSize: '13.5px',
                  fontWeight: 500,
                  cursor: 'pointer',
                }}
              >
                Hủy
              </button>
              <button
                type="button"
                disabled={disconnecting}
                onClick={handleConfirmDisconnect}
                aria-label="Xác nhận ngắt kết nối Gmail"
                style={{
                  padding: '8px 18px',
                  borderRadius: 'var(--radius-full)',
                  border: 'none',
                  backgroundColor: 'var(--md-error)',
                  color: '#ffffff',
                  fontSize: '13.5px',
                  fontWeight: 500,
                  cursor: disconnecting ? 'not-allowed' : 'pointer',
                }}
              >
                {disconnecting ? 'Đang ngắt...' : 'Ngắt kết nối'}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
};
