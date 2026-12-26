// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';

import '../i18n';
import i18n from '../i18n';
import { Markdown } from './Markdown';

beforeEach(async () => {
  await i18n.changeLanguage('vi');
});

describe('Markdown', () => {
  it('renders headings, lists and GFM tables', () => {
    const { container } = render(
      <Markdown text={'## Kế hoạch\n\n- Bước **một**\n- Bước hai\n\n| Máy | IP |\n|---|---|\n| VM | 192.168.116.15 |'} />,
    );
    expect(screen.getByRole('heading', { level: 2, name: 'Kế hoạch' })).toBeInTheDocument();
    expect(screen.getAllByRole('listitem')).toHaveLength(2);
    const table = screen.getByRole('table');
    expect(table.parentElement).toHaveClass('md-table');
    expect(within(table).getByText('192.168.116.15')).toBeInTheDocument();
    expect(container.querySelector('strong')?.textContent).toBe('một');
  });

  it('lets the keyboard reach a code block that scrolls sideways, without stray attributes (QA7-020)', () => {
    const { container } = render(<Markdown text={'```bash\ndocker compose up -d --build --remove-orphans\n```'} />);
    const pre = container.querySelector('pre');
    expect(pre).toHaveAttribute('tabindex', '0');
    expect(pre?.hasAttribute('node')).toBe(false);
  });

  it('does not pass the syntax-tree node down to the table and the code block (QA2-017)', () => {
    const { container } = render(<Markdown text={'| A | B |\n|---|---|\n| 1 | 2 |\n\n```js\nlet a = 1;\n```'} />);
    expect(container.querySelector('table')).not.toBeNull();
    expect(container.querySelector('pre')).not.toBeNull();
    expect(container.querySelector('[node]')).toBeNull();
  });

  it('shows raw HTML from the answer as text, never as elements', () => {
    const { container } = render(
      <Markdown text={'Xin chào <script>alert(1)</script><img src=x onerror="alert(2)"> <b>đậm</b>\n\n<iframe src="https://evil.example"></iframe>'} />,
    );
    expect(container.querySelector('script, iframe, b, img')).toBeNull();
    expect(container.querySelector('[onerror], [src]')).toBeNull();
    expect(container.textContent).toContain('<b>đậm</b>');
    expect(container.textContent).toContain('<img src=x onerror="alert(2)">');
    expect(container.textContent).toContain('<iframe src="https://evil.example"></iframe>');
  });

  it('does not load images, shows the alt text instead', () => {
    const { container } = render(<Markdown text={'![Sơ đồ mạng](https://tracker.example/p.png?chat=1)'} />);
    expect(container.querySelector('img')).toBeNull();
    expect(container.innerHTML).not.toContain('tracker.example');
    expect(screen.getByText('Sơ đồ mạng')).toBeInTheDocument();
  });

  it('drops unsafe link schemes and opens safe links in a new tab without a referrer', () => {
    render(<Markdown text={'[xấu](javascript:alert(1)) [dữ liệu](data:text/html,hi) [tốt](https://example.com/a)'} />);
    expect(screen.queryByRole('link', { name: 'xấu' })).toBeNull();
    expect(screen.queryByRole('link', { name: 'dữ liệu' })).toBeNull();
    expect(screen.getByText('xấu').closest('a')).toBeNull();
    const good = screen.getByRole('link', { name: /^tốt\s*\(example\.com\)$/ });
    expect(good).toHaveAttribute('href', 'https://example.com/a');
    expect(good).toHaveAttribute('target', '_blank');
    expect(good.getAttribute('rel')).toContain('noopener');
    expect(good.getAttribute('rel')).toContain('noreferrer');
  });

  it('names the site of a link whose text hides it', () => {
    render(<Markdown text={'[Tài liệu Microsoft](https://evil.example/?d=secret) và https://learn.microsoft.com/vi-vn'} />);
    expect(screen.getByRole('link', { name: /^Tài liệu Microsoft\s*\(evil\.example\)$/ })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'https://learn.microsoft.com/vi-vn' })).toBeInTheDocument();
  });

  it('knows other names of a language, and shows code in an unknown one as it is', () => {
    const { container } = render(<Markdown text={'```yml\na: 1\n```\n\n```rust\nfn main() {}\n```\n\n```\nplain\n```'} />);
    const [yaml, rust, plain] = [...container.querySelectorAll('pre code')];
    expect(yaml?.querySelector('.hljs-attr')).toHaveTextContent('a:');
    expect(rust).toHaveTextContent('fn main() {}');
    expect(rust?.querySelector('span')).toBeNull();
    expect(plain).not.toHaveClass('hljs');
  });

  it('highlights code, labels the language and copies the code', async () => {
    const user = userEvent.setup();
    const { container } = render(<Markdown text={'```powershell\nGet-Service -Name "Spooler"\n```'} />);
    expect(screen.getByText('powershell')).toBeInTheDocument();
    expect(container.querySelector('code.hljs')).not.toBeNull();
    expect(container.querySelector('.hljs-built_in, .hljs-keyword, .hljs-string')).not.toBeNull();
    await user.click(screen.getByRole('button', { name: 'Chép đoạn mã' }));
    expect(await screen.findByText('Đã chép')).toBeInTheDocument();
    await expect(navigator.clipboard.readText()).resolves.toBe('Get-Service -Name "Spooler"');
  });

  it('shows plain code for an unknown language without guessing', () => {
    const { container } = render(<Markdown text={'```\nshow running-config\n```'} />);
    expect(screen.getByText('Mã')).toBeInTheDocument();
    expect(container.querySelector('pre code')?.textContent).toBe('show running-config\n');
  });
});
