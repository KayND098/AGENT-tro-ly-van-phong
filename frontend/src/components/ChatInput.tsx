import { useState, useRef, useEffect } from 'react';
import { AppIcon } from './AppIcon';

interface ChatInputProps {
  onSend: (text: string) => void;
  disabled?: boolean;
}

export const ChatInput = ({ onSend, disabled }: ChatInputProps) => {
  const [text, setText] = useState('');
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 140)}px`;
    }
  }, [text]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleSubmit = () => {
    if (!text.trim() || disabled) return;
    onSend(text.trim());
    setText('');
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  };

  return (
    <div style={{
      maxWidth: '820px',
      margin: '0 auto',
      width: '100%',
      padding: '0 16px 16px 16px',
    }}>
      <div style={{
        display: 'flex',
        alignItems: 'flex-end',
        gap: '10px',
        backgroundColor: 'var(--md-surface)',
        borderRadius: 'var(--radius-xl)',
        padding: '10px 14px 10px 18px',
        border: 'none',
        boxShadow: 'var(--elevation-2)',
        transition: 'box-shadow var(--transition-fast), background var(--transition-fast)',
      }}>
        <textarea
          ref={textareaRef}
          className="chat-input-textarea"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Nhập yêu cầu"
          disabled={disabled}
          rows={1}
          aria-label="Nhập yêu cầu"
          style={{
            flex: 1,
            border: 'none',
            background: 'transparent',
            outline: 'none',
            boxShadow: 'none',
            resize: 'none',
            fontSize: '15px',
            lineHeight: '1.4',
            fontFamily: 'inherit',
            color: 'var(--md-on-surface)',
            maxHeight: '140px',
            padding: '5px 0',
          }}
        />

        <button
          onClick={handleSubmit}
          disabled={!text.trim() || disabled}
          aria-label="Gửi tin nhắn"
          style={{
            width: '36px',
            height: '36px',
            borderRadius: 'var(--radius-md)',
            backgroundColor: text.trim() && !disabled ? 'var(--md-primary)' : 'var(--md-surface-container)',
            color: text.trim() && !disabled ? 'var(--md-on-primary)' : 'var(--md-on-surface-variant)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            cursor: text.trim() && !disabled ? 'pointer' : 'not-allowed',
            transition: 'all var(--transition-fast)',
            flexShrink: 0,
          }}
        >
          <AppIcon name="arrow_up" size={18} />
        </button>
      </div>

      <div style={{
        fontSize: '11px',
        color: 'var(--md-on-surface-variant)',
        textAlign: 'center',
        marginTop: '6px',
      }}>
        Trợ lý hoạt động với cơ chế Human-in-the-loop: Mọi hành động nhạy cảm đều cần sự phê duyệt của bạn.
      </div>
    </div>
  );
};
