import type { ReactNode } from 'react';
import { FileText } from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

/** 平台签名报告链接：/api/v1/audit/tasks/{id}/report?sig=... 或 /api/v1/audit/reports/file/{name}?sig=... */
const REPORT_URL_BODY =
  '/api/v1/audit/(?:tasks/[^/\\s"\'`<>，,）)\\]]+/report' +
  '|reports/file/[^/\\s"\'`<>，,）)\\]]+)(?:\\?[^\\s"\'`<>，,）)\\]]*)?';
const REPORT_URL_TEST = new RegExp(REPORT_URL_BODY);
const REPORT_LINK_TOKEN_RE = new RegExp(
  '(?:\\[[^\\]]*\\]\\()?"?(' + REPORT_URL_BODY + ')"?\\)?',
  'g',
);

export function isReportLink(url?: string | null): boolean {
  return Boolean(url && REPORT_URL_TEST.test(url));
}

/** 把长签名报告链接（含 Markdown 包裹形式）渲染为简洁别名，隐藏完整 URL。 */
export function renderLinkedText(text: string): ReactNode {
  const parts: ReactNode[] = [];
  let last = 0;
  REPORT_LINK_TOKEN_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = REPORT_LINK_TOKEN_RE.exec(text)) !== null) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    const url = match[1];
    parts.push(
      <a
        key={`${match.index}-${url}`}
        className="cc-report-link"
        href={url}
        target="_blank"
        rel="noreferrer"
        title="打开报告文件"
      >
        <FileText size={11} /> 报告文件链接
      </a>,
    );
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

export function firstReportLink(text: string): string | null {
  REPORT_LINK_TOKEN_RE.lastIndex = 0;
  return REPORT_LINK_TOKEN_RE.exec(text)?.[1] || null;
}

/** 最终答复与报告预览通用 Markdown：报告链接强制显示为「报告文件链接」。 */
export function ReportMarkdown({
  children,
  className,
}: {
  children: string;
  className?: string;
}) {
  return (
    <div className={className}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a({ href, children: linkChildren, ...props }) {
            if (isReportLink(href)) {
              return (
                <a
                  className="cc-report-link"
                  href={href}
                  target="_blank"
                  rel="noreferrer"
                  {...props}
                >
                  <FileText size={11} /> 报告文件链接
                </a>
              );
            }
            return (
              <a href={href} target="_blank" rel="noreferrer" {...props}>
                {linkChildren}
              </a>
            );
          },
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
