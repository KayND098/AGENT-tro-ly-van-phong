import React from 'react';
import { AppIcon } from './AppIcon';

export interface ViewerFileData {
  title: string;
  subtitle?: string;
  kind: 'sheet' | 'doc';
  rows?: string[][];
  content?: string;
  webViewLink?: string;
}

interface FileViewerPanelProps {
  file: ViewerFileData;
  collapsed: boolean;
  onToggleCollapse: () => void;
}

/** Tách CSV đơn giản (hỗ trợ dấu ngoặc kép) thành mảng 2D để hiển thị dạng bảng. */
export function parseCsvToRows(csvText: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = '';
  let inQuotes = false;

  for (let i = 0; i < csvText.length; i++) {
    const ch = csvText[i];
    if (inQuotes) {
      if (ch === '"' && csvText[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (ch === '"') {
        inQuotes = false;
      } else {
        cell += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ',') {
      row.push(cell);
      cell = '';
    } else if (ch === '\r') {
      continue;
    } else if (ch === '\n') {
      row.push(cell);
      rows.push(row);
      row = [];
      cell = '';
    } else {
      cell += ch;
    }
  }
  if (cell.length > 0 || row.length > 0) {
    row.push(cell);
    rows.push(row);
  }
  return rows.filter((r) => r.some((c) => c.trim() !== ''));
}

export const FileViewerPanel: React.FC<FileViewerPanelProps> = ({ file, collapsed, onToggleCollapse }) => {
  const rows = file.rows || [];
  const colCount = rows.reduce((max, r) => Math.max(max, r.length), 0);

  if (collapsed) {
    return (
      <aside
        aria-label="Khung xem tài liệu đang thu gọn"
        style={{
          width: '44px',
          height: '100%',
          backgroundColor: 'var(--md-surface)',
          borderLeft: '1px solid var(--md-outline-variant)',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          paddingTop: '12px',
          gap: '12px',
          flexShrink: 0,
        }}
      >
        <button
          type="button"
          onClick={onToggleCollapse}
          title={`Mở rộng: ${file.title}`}
          aria-label="Mở rộng khung xem tài liệu"
          style={{
            width: '32px',
            height: '32px',
            borderRadius: 'var(--radius-sm)',
            backgroundColor: 'var(--md-primary-container)',
            color: 'var(--md-primary)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontWeight: 700,
            fontSize: '14px',
          }}
        >
          «
        </button>
        <div style={{ color: 'var(--md-primary)' }} title={file.title}>
          <AppIcon name={file.kind === 'sheet' ? 'table' : 'book'} size={18} />
        </div>
        <div
          style={{
            writingMode: 'vertical-rl',
            transform: 'rotate(180deg)',
            fontSize: '12px',
            fontWeight: 500,
            color: 'var(--md-on-surface-variant)',
            maxHeight: '220px',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
            userSelect: 'none',
          }}
          title={file.title}
        >
          {file.title}
        </div>
      </aside>
    );
  }

  return (
    <aside
      aria-label="Khung xem tài liệu bên phải"
      style={{
        width: '46%',
        minWidth: '360px',
        maxWidth: '720px',
        height: '100%',
        backgroundColor: 'var(--md-surface)',
        borderLeft: '1px solid var(--md-outline-variant)',
        display: 'flex',
        flexDirection: 'column',
        flexShrink: 0,
      }}
    >
      {/* Header */}
      <div
        style={{
          padding: '12px 16px',
          borderBottom: '1px solid var(--md-outline-variant)',
          backgroundColor: 'var(--md-surface-container-low)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '10px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
          <div
            style={{
              width: '32px',
              height: '32px',
              borderRadius: 'var(--radius-sm)',
              backgroundColor: 'var(--md-primary-container)',
              color: 'var(--md-primary)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0,
            }}
          >
            <AppIcon name={file.kind === 'sheet' ? 'table' : 'book'} size={16} />
          </div>
          <div style={{ minWidth: 0 }}>
            <div
              style={{
                fontSize: '14px',
                fontWeight: 600,
                color: 'var(--md-on-surface)',
                whiteSpace: 'nowrap',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
              }}
              title={file.title}
            >
              {file.title}
            </div>
            {file.subtitle && (
              <div style={{ fontSize: '11.5px', color: 'var(--md-on-surface-variant)' }}>
                {file.subtitle}
              </div>
            )}
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 }}>
          {file.webViewLink && (
            <a
              href={file.webViewLink}
              target="_blank"
              rel="noreferrer"
              style={{
                fontSize: '12px',
                fontWeight: 500,
                padding: '5px 10px',
                borderRadius: 'var(--radius-sm)',
                border: '1px solid var(--md-outline)',
                color: 'var(--md-primary)',
                textDecoration: 'none',
                backgroundColor: 'var(--md-surface)',
              }}
            >
              Mở gốc ↗
            </a>
          )}
          <button
            type="button"
            onClick={onToggleCollapse}
            title="Thu gọn khung xem"
            aria-label="Thu gọn khung xem tài liệu"
            style={{
              height: '30px',
              padding: '0 10px',
              borderRadius: 'var(--radius-sm)',
              border: '1px solid var(--md-outline)',
              backgroundColor: 'var(--md-surface)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '4px',
              fontSize: '12px',
              fontWeight: 500,
              color: 'var(--md-on-surface-variant)',
            }}
          >
            Thu gọn »
          </button>
        </div>
      </div>

      {/* Body */}
      <div style={{ flex: 1, overflow: 'auto', padding: file.kind === 'sheet' ? '0' : '18px 20px' }}>
        {file.kind === 'sheet' ? (
          rows.length === 0 ? (
            <div style={{ padding: '32px', textAlign: 'center', color: 'var(--md-on-surface-variant)', fontSize: '13.5px' }}>
              Bảng tính không có dữ liệu trong vùng đã chọn.
            </div>
          ) : (
            <table
              style={{
                width: '100%',
                borderCollapse: 'collapse',
                fontSize: '12.5px',
                color: 'var(--md-on-surface)',
              }}
            >
              <thead>
                <tr style={{ position: 'sticky', top: 0, zIndex: 2, backgroundColor: 'var(--md-primary-container)' }}>
                  <th
                    style={{
                      padding: '8px 10px',
                      borderBottom: '1px solid var(--md-outline)',
                      borderRight: '1px solid var(--md-outline-variant)',
                      color: 'var(--md-on-primary-container)',
                      fontWeight: 600,
                      textAlign: 'center',
                      width: '38px',
                    }}
                  >
                    #
                  </th>
                  {Array.from({ length: colCount }).map((_, cIdx) => (
                    <th
                      key={cIdx}
                      style={{
                        padding: '8px 12px',
                        borderBottom: '1px solid var(--md-outline)',
                        borderRight: '1px solid var(--md-outline-variant)',
                        color: 'var(--md-on-primary-container)',
                        fontWeight: 600,
                        textAlign: 'left',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {rows[0]?.[cIdx] ?? ''}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.slice(1).map((r, rIdx) => (
                  <tr
                    key={rIdx}
                    style={{
                      backgroundColor: rIdx % 2 === 1 ? 'var(--md-surface-container-low)' : 'var(--md-surface)',
                    }}
                  >
                    <td
                      style={{
                        padding: '7px 10px',
                        borderBottom: '1px solid var(--md-outline-variant)',
                        borderRight: '1px solid var(--md-outline-variant)',
                        color: 'var(--md-on-surface-variant)',
                        textAlign: 'center',
                        fontSize: '11.5px',
                      }}
                    >
                      {rIdx + 2}
                    </td>
                    {Array.from({ length: colCount }).map((_, cIdx) => (
                      <td
                        key={cIdx}
                        style={{
                          padding: '7px 12px',
                          borderBottom: '1px solid var(--md-outline-variant)',
                          borderRight: '1px solid var(--md-outline-variant)',
                          verticalAlign: 'top',
                          maxWidth: '280px',
                          wordBreak: 'break-word',
                        }}
                      >
                        {r[cIdx] ?? ''}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          )
        ) : (
          <div
            style={{
              whiteSpace: 'pre-wrap',
              fontSize: '13.5px',
              lineHeight: 1.7,
              color: 'var(--md-on-surface)',
            }}
          >
            {file.content || 'Không có nội dung hiển thị.'}
          </div>
        )}
      </div>
    </aside>
  );
};
