import { AppIcon, IconName } from './AppIcon';

interface EmptyStateProps {
  onSelectPrompt: (prompt: string) => void;
}

export const EmptyState: React.FC<EmptyStateProps> = ({ onSelectPrompt }) => {
  const suggestionChips: { icon: IconName; title: string; desc: string; prompt: string }[] = [
    {
      icon: 'mail',
      title: 'Tìm email của Minh',
      desc: 'Tìm kiếm nhanh các thư liên quan trong hộp thư',
      prompt: 'tìm email của Minh',
    },
    {
      icon: 'send',
      title: 'Gửi email cho Minh',
      desc: 'Tạo thư và yêu cầu xác nhận trước khi gửi',
      prompt: 'gửi email cho Minh nội dung Báo cáo tuần đã hoàn thành',
    },
    {
      icon: 'calendar',
      title: 'Xem lịch hôm nay',
      desc: 'Kiểm tra các sự kiện và cuộc họp sắp tới',
      prompt: 'xem lịch họp tuần này',
    },
    {
      icon: 'calendar_plus',
      title: 'Tạo lịch họp nhóm',
      desc: 'Lên lịch mới và xem trước trước khi xác nhận',
      prompt: 'tạo lịch họp nhóm vào 14h ngày mai với Minh',
    },
    {
      icon: 'table',
      title: 'Xóa 3 dòng sheet Khách hàng',
      desc: 'Xem trước dry-run an toàn trước khi xóa',
      prompt: 'xóa 3 dòng sheet Khách hàng',
    },
    {
      icon: 'book',
      title: 'Tra cứu quy trình nghỉ phép',
      desc: 'Tìm kiếm tài liệu nội bộ công ty (RAG)',
      prompt: 'tìm tài liệu về nghỉ phép',
    },
  ];

  return (
    <div style={{
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'center',
      justifyContent: 'center',
      minHeight: '58vh',
      padding: '28px 24px',
      textAlign: 'center',
      maxWidth: '760px',
      margin: '0 auto',
    }}>
      <div style={{
        fontSize: '28px',
        fontWeight: 600,
        color: 'var(--md-primary)',
        marginBottom: '6px',
        letterSpacing: '-0.3px',
      }}>
        Xin chào
      </div>

      <div style={{
        fontSize: '16px',
        fontWeight: 400,
        color: 'var(--md-on-surface-variant)',
        marginBottom: '28px',
      }}>
        Tôi có thể hỗ trợ gì cho công việc văn phòng của bạn hôm nay?
      </div>

      {/* Suggestion Chips Grid */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
        gap: '12px',
        width: '100%',
      }}>
        {suggestionChips.map((chip, idx) => (
          <button
            key={idx}
            onClick={() => onSelectPrompt(chip.prompt)}
            style={{
              padding: '14px 16px',
              borderRadius: 'var(--radius-lg)',
              backgroundColor: 'var(--md-surface)',
              border: '1px solid var(--md-outline-variant)',
              display: 'flex',
              alignItems: 'flex-start',
              gap: '12px',
              textAlign: 'left',
              cursor: 'pointer',
              transition: 'all var(--transition-fast)',
              boxShadow: 'var(--elevation-1)',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.backgroundColor = 'var(--md-primary-container)';
              e.currentTarget.style.borderColor = 'var(--md-primary)';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.backgroundColor = 'var(--md-surface)';
              e.currentTarget.style.borderColor = 'var(--md-outline-variant)';
            }}
          >
            <div style={{
              width: '40px',
              height: '40px',
              borderRadius: '11px',
              background: 'linear-gradient(180deg, #35AEFF 0%, #0E63CC 100%)',
              color: '#FFFFFF',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0,
              boxShadow: '0 2px 8px rgba(14, 99, 204, 0.25)',
            }}>
              <AppIcon name={chip.icon} size={19} />
            </div>
            <div>
              <div style={{ fontSize: '13.5px', fontWeight: 600, color: 'var(--md-on-surface)' }}>
                {chip.title}
              </div>
              <div style={{ fontSize: '12px', color: 'var(--md-on-surface-variant)', marginTop: '2px', lineHeight: 1.4 }}>
                {chip.desc}
              </div>
            </div>
          </button>
        ))}
      </div>
    </div>
  );
};
