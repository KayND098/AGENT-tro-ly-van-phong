import { useState, useEffect, useCallback } from 'react';
import { ChatMessage, ConversationSummary, PendingAction, SnackbarInfo, TabType, User } from './types';
import { TopBar } from './components/TopBar';
import { AppIcon } from './components/AppIcon';
import { FileViewerPanel, ViewerFileData, parseCsvToRows } from './components/FileViewerPanel';
import { Sidebar } from './components/Sidebar';
import { ChatView } from './components/ChatView';
import { PendingListView } from './components/PendingListView';
import { AuditLogView } from './components/AuditLogView';
import { DocumentsView } from './components/DocumentsView';
import { SnackbarContainer } from './components/Snackbar';
import { LoginPage } from './components/LoginPage';
import { GmailSettingsCard } from './components/GmailSettingsCard';
import { WorkspaceSettingsCard } from './components/WorkspaceSettingsCard';
import './theme.css';

const API_BASE_URL = import.meta.env.VITE_API_URL || '';

export function App() {
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  });
  const [user, setUser] = useState<User | null>(null);
  const [authChecking, setAuthChecking] = useState(true);
  const [authError, setAuthError] = useState<string | null>(null);

  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [isMobile, setIsMobile] = useState(false);
  const [activeTab, setActiveTab] = useState<TabType>('chat');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [pendingActions, setPendingActions] = useState<PendingAction[]>([]);
  const [viewerFile, setViewerFile] = useState<ViewerFileData | null>(null);
  const [viewerCollapsed, setViewerCollapsed] = useState(false);
  const [loading, setLoading] = useState(false);
  const [snackbars, setSnackbars] = useState<SnackbarInfo[]>([]);
  const [searchQuery, setSearchQuery] = useState('');

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  useEffect(() => {
    const handleResize = () => {
      const mobile = window.innerWidth < 768;
      setIsMobile(mobile);
      if (mobile) setSidebarOpen(false);
    };
    handleResize();
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  const showSnackbar = useCallback((message: string, type: SnackbarInfo['type'] = 'info') => {
    const id = Date.now().toString() + Math.random().toString().slice(2, 5);
    setSnackbars((prev) => [...prev, { id, message, type }]);
  }, []);

  const removeSnackbar = (id: string) => setSnackbars((prev) => prev.filter((s) => s.id !== id));

  // Kiểm tra phiên đăng nhập
  const checkAuth = useCallback(async () => {
    const params = new URLSearchParams(window.location.search);
    if (params.get('gmail_connected') === '1') {
      showSnackbar('Đã kết nối tài khoản Gmail thành công!', 'success');
      window.history.replaceState({}, '', window.location.pathname);
    }
    if (params.get('gmail_send_enabled') === '1') {
      showSnackbar('Đã cấp quyền gửi email qua Gmail thành công!', 'success');
      window.history.replaceState({}, '', window.location.pathname);
    }
    if (params.get('gmail_drafts_enabled') === '1') {
      showSnackbar('Đã bật quyền tạo thư nháp Gmail thành công!', 'success');
      window.history.replaceState({}, '', window.location.pathname);
    }
    if (params.get('calendar_connected') === '1') {
      showSnackbar('Đã kết nối Google Calendar thành công!', 'success');
      window.history.replaceState({}, '', window.location.pathname);
    }
    if (params.get('sheets_connected') === '1') {
      showSnackbar('Đã kết nối Google Sheets thành công!', 'success');
      window.history.replaceState({}, '', window.location.pathname);
    }
    const err = params.get('error') || params.get('auth_error');
    if (err) {
      const errorMap: Record<string, string> = {
        email_mismatch: 'Email Gmail không khớp tài khoản đang đăng nhập.',
        email_not_allowed: 'Tài khoản của bạn không nằm trong danh sách được cấp quyền thử nghiệm.',
        not_allowed: 'Tài khoản của bạn không nằm trong danh sách được cấp quyền thử nghiệm.',
        scope_changed: 'Bạn chưa cấp quyền đọc thư.',
        send_scope_missing: 'Bạn chưa cấp quyền gửi email.',
        draft_scope_missing: 'Bạn chưa cấp quyền tạo thư nháp Gmail.',
        calendar_scope_missing: 'Bạn chưa cấp quyền Google Calendar.',
        sheets_scope_missing: 'Bạn chưa cấp quyền Google Sheets.',
        session_mismatch: 'Phiên đăng nhập không khớp. Vui lòng thử kết nối lại.',
        state_invalid: 'Phiên kết nối hết hạn, thử lại.',
        state_expired: 'Phiên kết nối hết hạn, thử lại.',
        invalid_state: 'Phiên kết nối hết hạn, thử lại.',
        no_client_config: 'Ứng dụng chưa cấu hình Google.',
        demo_mode_no_gmail: 'Chế độ demo không hỗ trợ kết nối Gmail.',
        connect_failed: 'Kết nối thất bại, thử lại.',
        login_failed: 'Đăng nhập Google thất bại. Vui lòng thử lại.',
        nonce_mismatch: 'Xác thực không thành công (nonce không khớp).',
        token_exchange_failed: 'Không thể đổi mã xác thực với Google. Vui lòng thử lại.',
        id_token_invalid: 'Thông tin định danh Google không hợp lệ.',
        token_storage_error: 'Lỗi lưu trữ token bảo mật trên máy chủ (kiểm tra TOKEN_ENCRYPTION_KEY).',
        no_code: 'Không nhận được mã xác thực từ Google.',
        code_missing: 'Không nhận được mã xác thực từ Google.',
        auth_failed: 'Kết nối thất bại, thử lại.',
      };
      const friendlyMsg = errorMap[err] || 'Kết nối thất bại, thử lại.';
      setAuthError(friendlyMsg);
      showSnackbar(friendlyMsg, 'error');
      window.history.replaceState({}, '', window.location.pathname);
    }

    try {
      const res = await fetch(`${API_BASE_URL}/auth/me`, {
        credentials: 'same-origin',
        headers: { 'X-Requested-With': 'XMLHttpRequest' },
      });
      if (res.ok) {
        const data = await res.json();
        setUser(data);
      } else {
        setUser(null);
      }
    } catch {
      setUser(null);
    } finally {
      setAuthChecking(false);
    }
  }, [showSnackbar]);

  useEffect(() => {
    checkAuth();
  }, [checkAuth]);

  // Wrapper gọi API gửi kèm credentials và header CSRF
  const apiCall = useCallback(async (url: string, options: RequestInit = {}) => {
    const headers = new Headers(options.headers || {});
    headers.set('X-Requested-With', 'XMLHttpRequest');
    const res = await fetch(`${API_BASE_URL}${url}`, {
      ...options,
      headers,
      credentials: 'same-origin',
    });
    if (res.status === 401) {
      setUser(null);
      showSnackbar('Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.', 'warning');
      throw new Error('401_UNAUTHORIZED');
    }
    return res;
  }, [showSnackbar]);

  const handleLogout = async () => {
    const isDemo = Boolean(user?.demo_mode);
    try {
      await fetch(`${API_BASE_URL}/auth/logout`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'X-Requested-With': 'XMLHttpRequest' },
      });
    } catch (e) {
      console.error('Logout error:', e);
    }
    if (isDemo) {
      await checkAuth();
      showSnackbar('Đã làm mới phiên Demo.', 'info');
      return;
    }
    setUser(null);
    setMessages([]);
    setConversations([]);
    setActiveConversationId(null);
    setPendingActions([]);
    setSearchQuery('');
    showSnackbar('Đã đăng xuất thành công.', 'info');
  };

  const startGoogleIncrementalAuth = async (endpoint: string, fallbackMessage: string) => {
    try {
      const res = await apiCall(endpoint, { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.auth_url) {
        window.location.href = data.auth_url;
        return;
      }
      showSnackbar(data.message || fallbackMessage, 'error');
    } catch (e: any) {
      if (e?.message !== '401_UNAUTHORIZED') {
        showSnackbar('Không thể kết nối đến máy chủ.', 'error');
      }
    }
  };

  const handleConnectGmail = () => startGoogleIncrementalAuth('/auth/google/connect-gmail', 'Không thể khởi tạo kết nối Gmail.');
  const handleEnableSend = () => startGoogleIncrementalAuth('/auth/google/enable-send', 'Không thể khởi tạo cấp quyền gửi email.');
  const handleEnableDrafts = () => startGoogleIncrementalAuth('/auth/google/enable-drafts', 'Không thể khởi tạo quyền tạo thư nháp Gmail.');
  const handleConnectCalendar = () => startGoogleIncrementalAuth('/auth/google/connect-calendar', 'Không thể khởi tạo kết nối Google Calendar.');
  const handleConnectSheets = () => startGoogleIncrementalAuth('/auth/google/connect-sheets', 'Không thể khởi tạo kết nối Google Sheets.');
  const handleConnectDrive = () => startGoogleIncrementalAuth('/auth/google/connect-drive', 'Không thể khởi tạo kết nối Google Drive.');
  const handleConnectWorkspace = () => startGoogleIncrementalAuth('/auth/google/connect-workspace', 'Không thể khởi tạo liên kết Google Workspace.');

  const handleDisconnectGmail = async () => {
    try {
      const res = await apiCall('/auth/google/disconnect-gmail', {
        method: 'POST',
      });
      if (res.ok) {
        await checkAuth();
        showSnackbar('Đã ngắt kết nối Gmail thành công.', 'info');
      } else {
        const data = await res.json().catch(() => ({}));
        showSnackbar(data.message || 'Ngắt kết nối Gmail thất bại.', 'error');
      }
    } catch (e: any) {
      if (e?.message !== '401_UNAUTHORIZED') {
        showSnackbar('Không thể kết nối đến máy chủ.', 'error');
      }
    }
  };

  const fetchPendingActions = useCallback(async () => {
    if (!user) return;
    try {
      const res = await apiCall('/actions/pending');
      if (res.ok) {
        const data = await res.json();
        setPendingActions(data.actions || []);
      }
    } catch (e: any) {
      if (e?.message !== '401_UNAUTHORIZED') {
        console.error('Fetch pending error:', e);
      }
    }
  }, [user, apiCall]);

  const loadConversationMessages = useCallback(async (convId: string) => {
    try {
      const res = await apiCall(`/chat/conversations/${convId}/messages`);
      if (!res.ok) return;
      const data = await res.json();
      const hydrated: ChatMessage[] = (data.messages || []).map((m: any) => ({
        id: m.id,
        role: m.role,
        content: m.content || '',
        type: m.type || undefined,
        tool_name: m.tool_name || undefined,
        risk_level: m.risk_level || undefined,
        result: m.result ?? undefined,
        pending_action: m.pending_action ?? null,
        timestamp: m.created_at
          ? new Date(m.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
          : '',
      }));
      setMessages(hydrated);
      setActiveConversationId(convId);
      if (user) {
        try { localStorage.setItem(`office_last_conv_${user.id}`, convId); } catch {}
      }
    } catch (e: any) {
      if (e?.message !== '401_UNAUTHORIZED') {
        showSnackbar('Không thể tải nội dung cuộc trò chuyện.', 'error');
      }
    }
  }, [user, apiCall, showSnackbar]);

  const fetchConversations = useCallback(async (restoreLast = false) => {
    if (!user) return;
    try {
      const res = await apiCall('/chat/conversations');
      if (!res.ok) return;
      const data = await res.json();
      const list: ConversationSummary[] = data.conversations || [];
      setConversations(list);
      if (restoreLast) {
        let savedId: string | null = null;
        try { savedId = localStorage.getItem(`office_last_conv_${user.id}`); } catch {}
        if (savedId && list.some((c) => c.id === savedId)) {
          await loadConversationMessages(savedId);
        }
      }
    } catch (e: any) {
      if (e?.message !== '401_UNAUTHORIZED') {
        console.error('Fetch conversations error:', e);
      }
    }
  }, [user, apiCall, loadConversationMessages]);

  useEffect(() => {
    if (user) {
      fetchPendingActions();
      fetchConversations(true);
    }
  }, [user, fetchPendingActions, fetchConversations]);

  const handleSelectConversation = async (convId: string) => {
    setActiveTab('chat');
    await loadConversationMessages(convId);
  };

  const handleRenameConversation = async (convId: string, newTitle: string) => {
    try {
      const res = await apiCall(`/chat/conversations/${convId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: newTitle }),
      });
      if (!res.ok) throw new Error('Đổi tên thất bại');
      const data = await res.json();
      setConversations((prev) =>
        prev.map((c) => (c.id === convId ? { ...c, title: data.conversation?.title || newTitle } : c))
      );
      showSnackbar('Đã đổi tên cuộc trò chuyện.', 'success');
    } catch (e: any) {
      if (e?.message !== '401_UNAUTHORIZED') {
        showSnackbar('Không thể đổi tên cuộc trò chuyện.', 'error');
      }
      throw e;
    }
  };

  const handleDeleteConversation = async (convId: string) => {
    try {
      const res = await apiCall(`/chat/conversations/${convId}`, { method: 'DELETE' });
      if (!res.ok) throw new Error('Xóa thất bại');
      setConversations((prev) => prev.filter((c) => c.id !== convId));
      if (activeConversationId === convId) {
        setActiveConversationId(null);
        setMessages([]);
        if (user) {
          try { localStorage.removeItem(`office_last_conv_${user.id}`); } catch {}
        }
      }
      showSnackbar('Đã xóa cuộc trò chuyện.', 'info');
    } catch (e: any) {
      if (e?.message !== '401_UNAUTHORIZED') {
        showSnackbar('Không thể xóa cuộc trò chuyện.', 'error');
      }
      throw e;
    }
  };

  const handleSend = async (text: string) => {
    if (!text.trim() || loading) return;
    const userMsg: ChatMessage = {
      id: Date.now().toString(),
      role: 'user',
      content: text,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };

    setMessages((prev) => [...prev, userMsg]);
    setLoading(true);

    try {
      const payload = [...messages, userMsg].map((m) => ({ role: m.role, content: m.content }));
      const res = await apiCall('/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ messages: payload, conversation_id: activeConversationId }),
      });
      if (!res.ok) throw new Error(`HTTP error ${res.status}`);
      const data = await res.json();

      if (data.conversation_id) {
        setActiveConversationId(data.conversation_id);
        if (user) {
          try { localStorage.setItem(`office_last_conv_${user.id}`, data.conversation_id); } catch {}
        }
        fetchConversations(false);
      }

      const assistantMsg: ChatMessage = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: data.content || '',
        type: data.type,
        tool_name: data.tool_name,
        risk_level: data.risk_level,
        result: data.result,
        pending_action: data.pending_action,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };

      setMessages((prev) => [...prev, assistantMsg]);

      // Tự động mở khung xem file bên phải khi AI đọc Google Sheets (read_range) hoặc Google Docs/Sheets (read_drive_file)
      const resObj = data.result;
      if (data.tool_name === 'read_range' && resObj && Array.isArray(resObj.values)) {
        const sid = resObj.spreadsheet_id;
        setViewerFile({
          title: resObj.sheet_name ? `Bảng tính — ${resObj.sheet_name}` : 'Google Sheets',
          subtitle: resObj.range ? `Vùng ${resObj.range}` : undefined,
          kind: 'sheet',
          rows: resObj.values,
          webViewLink: sid ? `https://docs.google.com/spreadsheets/d/${sid}/edit` : undefined,
        });
        setViewerCollapsed(false);
      } else if (data.tool_name === 'read_drive_file' && resObj && typeof resObj.content === 'string') {
        const isSheet = resObj.mime_type === 'application/vnd.google-apps.spreadsheet';
        setViewerFile({
          title: resObj.name || 'Tài liệu Google Drive',
          subtitle: isSheet ? 'Google Sheets' : 'Google Docs / Tài liệu',
          kind: isSheet ? 'sheet' : 'doc',
          rows: isSheet ? parseCsvToRows(resObj.content) : undefined,
          content: isSheet ? undefined : resObj.content,
          webViewLink: resObj.web_view_link || undefined,
        });
        setViewerCollapsed(false);
      }

      if (data.pending_action) {
        setPendingActions((prev) => [data.pending_action, ...prev]);
        showSnackbar('Có 1 hành động mới cần bạn xác nhận', 'warning');
      }
    } catch (err: any) {
      if (err.message !== '401_UNAUTHORIZED') {
        showSnackbar(`Lỗi kết nối: ${err.message}`, 'error');
      }
    } finally {
      setLoading(false);
    }
  };

  const syncActionInMessages = useCallback((actionId: string, patch: Partial<PendingAction>) => {
    setMessages((prev) =>
      prev.map((m) =>
        m.pending_action?.id === actionId
          ? { ...m, pending_action: { ...m.pending_action, ...patch } }
          : m
      )
    );
  }, []);

  const handleApprove = async (actionId: string, editedArgs?: Record<string, any>): Promise<PendingAction | void> => {
    try {
      const res = await apiCall(`/actions/${actionId}/approve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(editedArgs ? { edited_args: editedArgs } : {}),
      });
      const data = await res.json();
      if (!res.ok) {
        const errCode = data.detail?.error;
        const approveErrorMap: Record<string, string> = {
          send_disabled: 'Chức năng gửi email thật đang tắt trên máy chủ.',
          recipient_not_allowed: 'Người nhận không nằm trong danh sách cho phép.',
          send_scope_missing: 'Bạn chưa cấp quyền gửi email. Vui lòng bấm "Cho phép gửi email".',
          daily_limit: 'Bạn đã vượt giới hạn gửi email trong ngày.',
          gmail_not_connected: 'Bạn chưa kết nối Gmail hoặc kết nối đã hết hạn.',
          too_many_recipients: 'Tối đa 5 người nhận (To + Cc).',
          bcc_not_supported: 'Hệ thống không hỗ trợ gửi Bcc.',
          invalid_header: 'Tiêu đề hoặc địa chỉ email không hợp lệ.',
          invalid_recipient: 'Địa chỉ email người nhận không hợp lệ.',
          subject_too_long: 'Tiêu đề email tối đa 200 ký tự.',
          body_too_long: 'Nội dung email tối đa 20.000 ký tự.',
          send_failed: 'Không thể gửi email qua Gmail lúc này.',
          calendar_not_connected: 'Bạn chưa kết nối Google Calendar. Vui lòng vào Cài đặt -> Google Workspace.',
          sheets_not_connected: 'Bạn chưa kết nối Google Sheets. Vui lòng vào Cài đặt -> Google Workspace.',
          spreadsheet_id_missing: 'Thiếu GOOGLE_SHEETS_DEFAULT_ID hoặc spreadsheet_id.',
          too_many_rows: 'Vượt quá giới hạn an toàn 100 dòng mỗi lần thao tác.',
          too_many_attendees: 'Tối đa 20 người tham dự cho mỗi sự kiện.',
        };
        const errorMsg = (errCode && approveErrorMap[errCode]) || data.detail?.message || data.detail || 'Lỗi khi duyệt';
        if (res.status !== 422 && (data.action?.status === 'FAILED' || res.status === 409)) {
          syncActionInMessages(actionId, {
            status: data.action?.status || 'FAILED',
            result: data.action?.result || { message: String(errorMsg) },
            preview: data.action?.preview,
          });
          setPendingActions((prev) => prev.filter((a) => a.id !== actionId));
        }
        const err: any = new Error(typeof errorMsg === 'string' ? errorMsg : JSON.stringify(errorMsg));
        err.status = res.status;
        err.code = errCode;
        throw err;
      }

      const updatedAction: PendingAction | undefined = data.action;
      if (updatedAction) {
        syncActionInMessages(actionId, updatedAction);
      } else {
        syncActionInMessages(actionId, { status: 'APPROVED', edited_args: editedArgs ?? null });
      }
      showSnackbar('✓ Đã duyệt và thực thi thành công!', 'success');
      setPendingActions((prev) => prev.filter((a) => a.id !== actionId));
      return updatedAction;
    } catch (err: any) {
      if (err.status !== 422 && err.message !== '401_UNAUTHORIZED') {
        showSnackbar(`Duyệt thất bại: ${err.message}`, 'error');
      }
      throw err;
    }
  };

  const handleReject = async (actionId: string) => {
    try {
      const res = await apiCall(`/actions/${actionId}/reject`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reason: 'Người dùng hủy bỏ' }),
      });
      if (!res.ok) throw new Error('Lỗi khi hủy');
      syncActionInMessages(actionId, { status: 'REJECTED' });
      showSnackbar('✕ Đã hủy bỏ hành động.', 'info');
      setPendingActions((prev) => prev.filter((a) => a.id !== actionId));
    } catch (err: any) {
      if (err.message !== '401_UNAUTHORIZED') {
        showSnackbar(`Hủy thất bại: ${err.message}`, 'error');
      }
      throw err;
    }
  };

  // 1. Đang kiểm tra auth
  if (authChecking) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh', backgroundColor: 'var(--md-surface)' }}>
        <div style={{ color: 'var(--md-primary)', fontSize: '14px', fontWeight: 500 }}>Đang tải...</div>
      </div>
    );
  }

  // 2. Chưa đăng nhập -> Hiện màn hình Login
  if (!user) {
    return (
      <>
        <LoginPage errorMessage={authError} />
        <SnackbarContainer snackbars={snackbars} onDismiss={removeSnackbar} />
      </>
    );
  }

  // 3. Đã đăng nhập -> Hiện ứng dụng chính
  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100vh', width: '100vw', overflow: 'hidden' }}>
      <TopBar
        onToggleSidebar={() => setSidebarOpen((prev) => !prev)}
        theme={theme}
        onToggleTheme={() => setTheme((prev) => (prev === 'light' ? 'dark' : 'light'))}
        user={user}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        onLogout={handleLogout}
        onConnectGmail={handleConnectGmail}
        onDisconnectGmail={handleDisconnectGmail}
      />
      {user?.demo_mode && (
        <div
          role="status"
          style={{
            backgroundColor: 'var(--md-warning-container)',
            color: 'var(--md-on-warning-container)',
            padding: '6px 16px',
            fontSize: '12.5px',
            fontWeight: 500,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '8px',
            borderBottom: '1px solid var(--md-outline-variant)',
            userSelect: 'none',
          }}
        >
          <AppIcon name="info" size={15} />
          <span>Chế độ dùng thử (Demo): dữ liệu mẫu nội bộ, chưa kết nối Gmail</span>
        </div>
      )}
      <div style={{ display: 'flex', flex: 1, overflow: 'hidden', position: 'relative' }}>
        <Sidebar
          isOpen={sidebarOpen}
          isMobile={isMobile}
          onCloseMobile={() => setSidebarOpen(false)}
          activeTab={activeTab}
          onSelectTab={setActiveTab}
          onNewChat={async () => {
            setMessages([]);
            setActiveConversationId(null);
            setActiveTab('chat');
            if (user) {
              try { localStorage.removeItem(`office_last_conv_${user.id}`); } catch {}
            }
            try {
              await apiCall('/chat/clear', { method: 'POST' });
            } catch (e) {
              console.debug('Clear chat history error', e);
            }
          }}
          pendingCount={pendingActions.length}
          conversations={conversations}
          activeConversationId={activeConversationId}
          onSelectConversation={handleSelectConversation}
          onRenameConversation={handleRenameConversation}
          onDeleteConversation={handleDeleteConversation}
        />
        <main style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column' }}>
          {activeTab === 'chat' && (
            <ChatView
              messages={messages}
              loading={loading}
              user={user}
              searchQuery={searchQuery}
              onSend={handleSend}
              onApprove={handleApprove}
              onReject={handleReject}
              onEditPlaceholder={() => showSnackbar('Chức năng đang phát triển', 'warning')}
              onConnectGmail={handleConnectGmail}
              onEnableSend={handleEnableSend}
              onEnableDrafts={handleEnableDrafts}
              onConnectCalendar={handleConnectCalendar}
              onConnectSheets={handleConnectSheets}
            />
          )}
          {activeTab === 'pending' && (
            <PendingListView
              pendingActions={pendingActions}
              user={user}
              searchQuery={searchQuery}
              onApprove={handleApprove}
              onReject={handleReject}
              onEditPlaceholder={() => showSnackbar('Chức năng đang phát triển', 'warning')}
              onRefresh={fetchPendingActions}
              onEnableSend={handleEnableSend}
            />
          )}
          {activeTab === 'documents' && (
            <DocumentsView
              apiCall={apiCall}
              searchQuery={searchQuery}
              onNotify={showSnackbar}
              onAskAboutDoc={(filename) => {
                const stem = filename.replace(/\.[^/.]+$/, '').replace(/[_-]+/g, ' ');
                setActiveTab('chat');
                handleSend(`tìm tài liệu về ${stem}`);
              }}
            />
          )}
          {activeTab === 'audit' && (
            <AuditLogView
              apiUrl={API_BASE_URL}
              searchQuery={searchQuery}
              onUnauthorized={() => {
                setUser(null);
                showSnackbar('Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.', 'warning');
              }}
            />
          )}
          {activeTab === 'settings' && (
            <div style={{ padding: '24px 16px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
              <GmailSettingsCard
                user={user}
                onConnectGmail={handleConnectGmail}
                onDisconnectGmail={handleDisconnectGmail}
                onEnableSend={handleEnableSend}
              />
              <WorkspaceSettingsCard
                user={user}
                onConnectAllWorkspace={handleConnectWorkspace}
                onEnableDrafts={handleEnableDrafts}
                onConnectCalendar={handleConnectCalendar}
                onConnectSheets={handleConnectSheets}
                onConnectDrive={handleConnectDrive}
              />
            </div>
          )}
        </main>
        {activeTab === 'chat' && viewerFile && !isMobile && (
          <FileViewerPanel
            file={viewerFile}
            collapsed={viewerCollapsed}
            onToggleCollapse={() => setViewerCollapsed((v) => !v)}
          />
        )}
      </div>
      <SnackbarContainer snackbars={snackbars} onDismiss={removeSnackbar} />
    </div>
  );
}

export default App;
