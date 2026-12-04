export type Role = 'user' | 'assistant' | 'system';

export interface GmailStatus {
  connected: boolean;
  email?: string | null;
  status: 'connected' | 'expired' | 'not_connected';
  can_read?: boolean;
  can_send?: boolean;
  can_draft?: boolean;
}

export interface WorkspaceStatus {
  calendar_connected: boolean;
  sheets_connected: boolean;
  drive_connected?: boolean;
  gmail_can_draft?: boolean;
  providers?: {
    email: string;
    calendar: string;
    sheets: string;
    drive?: string;
  };
}

export interface User {
  id: number;
  email: string;
  name: string;
  picture?: string | null;
  gmail_connected?: boolean;
  gmail?: GmailStatus;
  workspace?: WorkspaceStatus;
  demo_mode?: boolean;
}

export interface PendingAction {
  id: string;
  tool_name: string;
  original_args: Record<string, any>;
  edited_args?: Record<string, any> | null;
  preview: Record<string, any>;
  risk_level: 'read' | 'reversible' | 'confirm';
  status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'EXPIRED' | 'FAILED';
  result?: any;
  created_at: string;
  expires_at: string;
  updated_at?: string;
}

export interface ChatMessage {
  id: string;
  role: Role;
  content: string;
  type?: 'text' | 'tool_executed' | 'confirm_required' | 'error';
  tool_name?: string;
  risk_level?: string;
  result?: any;
  pending_action?: PendingAction | null;
  timestamp: string;
}

export interface AuditLogItem {
  id: number;
  action_id?: string | null;
  action_type: string;
  tool_name: string;
  original_args: string;
  edited_args?: string | null;
  result?: string | null;
  status: string;
  created_at: string;
}

export interface SnackbarInfo {
  id: string;
  message: string;
  type?: 'info' | 'success' | 'warning' | 'error';
  actionLabel?: string;
  onAction?: () => void;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count?: number;
}

export interface DocumentItem {
  filename: string;
  extension: string;
  size_bytes: number;
  chunk_count: number;
  updated_at: string;
  is_sample?: boolean;
}

export type TabType = 'chat' | 'pending' | 'documents' | 'audit' | 'settings';
