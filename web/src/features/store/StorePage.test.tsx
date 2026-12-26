// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, PhoneScreen } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import type { StoreItem, StorePlan } from './api';
import { StorePage } from './StorePage';

const DIGEST = 'a'.repeat(64);

function item(id: string, extra: Partial<StoreItem> = {}): StoreItem {
  return {
    id,
    kind: 'agent',
    name: { vi: `Tên ${id}`, en: `Name ${id}` },
    description: { vi: `Mô tả ${id}`, en: `About ${id}` },
    category: 'Marketing',
    version: '1.0.0',
    tier: 'data',
    license: 'MIT',
    author: { name: 'Ai đó', url: 'https://example.org/a' },
    homepage: '',
    count: 1,
    featured: false,
    size: 4200,
    installed: null,
    update: false,
    ...extra,
  };
}

const ITEMS = [
  item('seo', { featured: true }),
  item('van-phong', { category: 'Văn phòng' }),
  item('ky-nang-ma', {
    kind: 'skill',
    tier: 'code',
    count: 3,
    license: 'Apache-2.0',
  }),
  item('da-cai', {
    installed: { version: '1.0.0' },
  }),
  item('co-ban-moi', {
    version: '1.1.0',
    installed: { version: '1.0.0' },
    update: true,
  }),
];

function plan(id: string, extra: Partial<StorePlan> = {}): StorePlan {
  return {
    id,
    kind: 'agent',
    version: '1.0.0',
    tier: 'data',
    sha256: DIGEST,
    size: 4200,
    license: 'MIT',
    license_text: 'MIT License text',
    notice: 'Nguồn: ví dụ',
    agents: [{ slug: 'seo', name: 'Chuyên gia SEO', role: 'r', state: 'new' }],
    skills: [],
    code_files: [],
    skipped_files: 0,
    installed_version: null,
    ...extra,
  };
}

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({
    'GET /api/store': () =>
      jsonResponse(200, {
        source: 'online',
        updated: '2026-12-21',
        error: '',
        items: ITEMS,
      }),
    'GET /api/store/items/seo': () => jsonResponse(200, plan('seo')),
    'GET /api/store/items/ky-nang-ma': () =>
      jsonResponse(
        200,
        plan('ky-nang-ma', {
          kind: 'skill',
          tier: 'code',
          agents: [],
          skills: [
            {
              slug: 'ma',
              name: 'Kỹ năng mã',
              description: 'd',
              scripts: ['scripts/chay.py'],
              files: 2,
              state: 'new',
            },
          ],
          code_files: ['ma/scripts/chay.py'],
          skipped_files: 4,
        }),
      ),
    'POST /api/store/items/seo/install': () =>
      jsonResponse(201, {
        id: 'seo',
        version: '1.0.0',
        update: false,
        commit: 'c1',
        agents: ['seo'],
        skills: [],
        switched_off: [],
        skipped: [],
      }),
    'GET /api/store/items/seo/content': () =>
      jsonResponse(200, { path: 'agents/seo.md', text: 'Bạn là <b>chuyên gia</b> SEO.', sha256: DIGEST }),
    'GET /api/store/items/ky-nang-ma/content': () =>
      jsonResponse(200, { path: 'skills/ma/scripts/chay.py', text: 'print("xin\u200bchao")', sha256: DIGEST }),
    'DELETE /api/store/items/da-cai': () => jsonResponse(200, { id: 'da-cai', removed: ['da-cai', 'phu'], kept: [], commits: ['aaa1111', 'bbb2222'] }),
    'POST /api/brain/revert': () => jsonResponse(200, { commit: 'c2' }),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

function calls(key: string) {
  return api.fn.mock.calls.filter(([url, init]) =>
    `${init?.method ?? 'GET'} ${String(url).split('?')[0]}`.endsWith(key),
  );
}

function show() {
  render(
    <MemoryRouter>
      <StorePage />
    </MemoryRouter>,
  );
}

async function kind(user: ReturnType<typeof userEvent.setup>, value: 'all' | 'featured' | 'agent' | 'skill') {
  await user.selectOptions(screen.getByRole('combobox', { name: 'Loại' }), value);
}

describe('StorePage', () => {
  it('opens on Khuyên dùng and moves between the kinds in the Loại menu', async () => {
    show();
    const user = userEvent.setup();
    expect(await screen.findByText('Tên seo')).toBeInTheDocument();
    expect(screen.queryByText('Tên van-phong')).toBeNull();
    const menu = screen.getByRole('combobox', { name: 'Loại' });
    expect(
      within(menu)
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual(['Tất cả (5)', 'Khuyên dùng (1)', 'Trợ lý (4)', 'Kỹ năng (1)']);
    expect(menu).toHaveValue('featured');
    await user.selectOptions(menu, 'agent');
    expect(screen.getByText('Tên van-phong')).toBeInTheDocument();
    expect(screen.queryByText('Tên ky-nang-ma')).toBeNull();
    await user.selectOptions(menu, 'skill');
    expect(screen.getByText('Tên ky-nang-ma')).toBeInTheDocument();
    expect(screen.getByText('Có mã chạy')).toBeInTheDocument();
    // Tất cả holds both the assistants and the skills.
    await user.selectOptions(menu, 'all');
    expect(screen.getByText('Tên van-phong')).toBeInTheDocument();
    expect(screen.getByText('Tên ky-nang-ma')).toBeInTheDocument();
    expect(screen.getAllByRole('listitem')).toHaveLength(5);
  });

  it('shows one tab per group of the chosen kind, with Tất cả first', async () => {
    show();
    const user = userEvent.setup();
    await screen.findByText('Tên seo');
    await kind(user, 'agent');
    const tabs = within(screen.getByRole('tablist', { name: 'Nhóm' }));
    expect(tabs.getAllByRole('tab').map((t) => t.textContent)).toEqual(['Tất cả 4', 'Marketing 3', 'Văn phòng 1']);
    expect(tabs.getByRole('tab', { name: /^Tất cả/ })).toHaveAttribute('aria-selected', 'true');
    await user.click(tabs.getByRole('tab', { name: /^Văn phòng/ }));
    expect(tabs.getByRole('tab', { name: /^Văn phòng/ })).toHaveAttribute('aria-selected', 'true');
    expect(screen.queryByText('Tên seo')).toBeNull();
    expect(screen.getByText('Tên van-phong')).toBeInTheDocument();
    // Another kind starts again from Tất cả.
    await kind(user, 'skill');
    expect(screen.getByRole('tab', { name: /^Tất cả/ })).toHaveAttribute('aria-selected', 'true');
  });

  it('filters by search and group, and follows the language', async () => {
    show();
    const user = userEvent.setup();
    await screen.findByText('Tên seo');
    await kind(user, 'agent');
    await user.type(screen.getByRole('searchbox'), 'van-phong');
    expect(screen.queryByText('Tên seo')).toBeNull();
    expect(screen.getByText('Tên van-phong')).toBeInTheDocument();
    await user.clear(screen.getByRole('searchbox'));
    await user.click(screen.getByRole('tab', { name: /^Văn phòng/ }));
    expect(screen.queryByText('Tên seo')).toBeNull();
    // QA4-012: a search made on one group says where its results are, and the numbers on the
    // group tabs follow the search words.
    await user.type(screen.getByRole('searchbox'), 'seo');
    expect(screen.getByText(/Không có mục nào khớp trong nhóm này. Có 1 kết quả ở nhóm khác./)).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /^Văn phòng/ })).toHaveTextContent('Văn phòng 0');
    expect(screen.getByRole('tab', { name: /^Marketing/ })).toHaveTextContent('Marketing 1');
    await user.click(screen.getByRole('button', { name: 'Xem ở mọi nhóm' }));
    expect(screen.getByText('Tên seo')).toBeInTheDocument();
    await user.clear(screen.getByRole('searchbox'));
    await user.click(screen.getByRole('tab', { name: /^Văn phòng/ }));
    await i18n.changeLanguage('en');
    expect(await screen.findByText('Name van-phong')).toBeInTheDocument();
  });

  it('finds packs without accents and says when "Tất cả" holds more (QA2-15)', async () => {
    show();
    const user = userEvent.setup();
    await screen.findByText('Tên seo');
    await user.type(screen.getByRole('searchbox'), 'van phong');
    expect(screen.getByText('Không có mục nào khớp.')).toBeInTheDocument();
    expect(screen.getByText(/Mục Tất cả có 1 gói khớp\./)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Xem tất cả' }));
    expect(screen.getByText('Tên van-phong')).toBeInTheDocument();
    expect(screen.queryByText(/gói khớp/)).toBeNull();
  });

  it('names the groups in English on the English page (QA2-22)', async () => {
    await i18n.changeLanguage('en');
    show();
    const user = userEvent.setup();
    await screen.findByText('Name seo');
    await user.selectOptions(screen.getByRole('combobox', { name: 'Kind' }), 'all');
    expect(screen.getByRole('tab', { name: /^Office/ })).toBeInTheDocument();
    expect(screen.queryByText(/Văn phòng/)).toBeNull();
    await user.type(screen.getByRole('searchbox'), 'office');
    expect(screen.getByText('Name van-phong')).toBeInTheDocument();
  });

  it('shows 16 cards a page and moves between pages', async () => {
    const many = Array.from({ length: 45 }, (_, i) => item(`goi-${String(i + 1).padStart(2, '0')}`));
    api = routedFetch({
      'GET /api/store': () => jsonResponse(200, { source: 'online', updated: '', error: '', items: many }),
    });
    vi.stubGlobal('fetch', api.fn);
    show();
    const user = userEvent.setup();
    await screen.findByRole('combobox', { name: 'Loại' });
    await kind(user, 'agent');
    expect(screen.getAllByRole('button', { name: /^Xem và cài/ })).toHaveLength(16);
    const pager = within(screen.getByRole('navigation', { name: 'Các trang' }));
    expect(pager.getByText('Trang 1/3')).toBeInTheDocument();
    expect(pager.getByRole('button', { name: /Trước/ })).toHaveAttribute('aria-disabled', 'true');
    expect(pager.getByRole('button', { name: 'Trang 1' })).toHaveAttribute('aria-current', 'page');
    await user.click(pager.getByRole('button', { name: 'Trang 3' }));
    expect(screen.getAllByRole('button', { name: /^Xem và cài/ })).toHaveLength(13);
    expect(screen.getByText('Tên goi-45')).toBeInTheDocument();
    expect(pager.getByRole('button', { name: /Sau/ })).toHaveAttribute('aria-disabled', 'true');
    await user.click(pager.getByRole('button', { name: /Trước/ }));
    expect(screen.getByText('Tên goi-17')).toBeInTheDocument();
    expect(screen.queryByText('Tên goi-45')).toBeNull();
    // A search starts again from page 1 and hides the pager when one page is enough.
    await user.type(screen.getByRole('searchbox'), 'goi-0');
    expect(screen.getAllByRole('button', { name: /^Xem và cài/ })).toHaveLength(9);
    expect(screen.queryByRole('navigation', { name: 'Các trang' })).toBeNull();
  });

  it('keeps the keyboard focus on Sau at the last page and goes back to page 1 on a new kind or group', async () => {
    const many = Array.from({ length: 45 }, (_, i) => ({
      ...item(`goi-${String(i + 1).padStart(2, '0')}`),
      category: i < 25 ? 'Nhóm A' : 'Nhóm B',
    }));
    api = routedFetch({
      'GET /api/store': () => jsonResponse(200, { source: 'online', updated: '', error: '', items: many }),
    });
    vi.stubGlobal('fetch', api.fn);
    show();
    const user = userEvent.setup();
    await screen.findByRole('combobox', { name: 'Loại' });
    await kind(user, 'agent');
    const pager = within(screen.getByRole('navigation', { name: 'Các trang' }));
    const next = pager.getByRole('button', { name: /Sau/ });
    next.focus();
    await user.keyboard('{Enter}{Enter}');
    expect(pager.getByText('Trang 3/3')).toBeInTheDocument();
    expect(next).toHaveFocus();
    await user.keyboard('{Enter}');
    expect(pager.getByText('Trang 3/3')).toBeInTheDocument();
    // A group tab starts again from page 1.
    await user.click(screen.getByRole('tab', { name: /^Nhóm A/ }));
    expect(screen.getAllByRole('button', { name: /^Xem và cài/ })).toHaveLength(16);
    await user.click(within(screen.getByRole('navigation', { name: 'Các trang' })).getByRole('button', { name: 'Trang 2' }));
    expect(screen.getAllByRole('button', { name: /^Xem và cài/ })).toHaveLength(9);
    // A new kind does too.
    await kind(user, 'skill');
    expect(screen.queryByRole('navigation', { name: 'Các trang' })).toBeNull();
    await kind(user, 'agent');
    expect(within(screen.getByRole('navigation', { name: 'Các trang' })).getByText('Trang 1/3')).toBeInTheDocument();
  });

  it('falls back to Tất cả when the chosen group is gone after a refresh', async () => {
    const withGroups = [
      { ...item('a1'), category: 'Nhóm A' },
      { ...item('b1'), category: 'Nhóm B' },
    ];
    let rows = withGroups;
    api = routedFetch({
      'GET /api/store': () => jsonResponse(200, { source: 'online', updated: '', error: '', items: rows }),
    });
    vi.stubGlobal('fetch', api.fn);
    show();
    const user = userEvent.setup();
    await screen.findByRole('combobox', { name: 'Loại' });
    await kind(user, 'agent');
    await user.click(screen.getByRole('tab', { name: /^Nhóm B/ }));
    expect(screen.queryByText('Tên a1')).toBeNull();
    rows = withGroups.slice(0, 1);
    await user.click(screen.getByRole('button', { name: /Làm mới danh mục/ }));
    expect(await screen.findByText('Tên a1')).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /^Tất cả/ })).toHaveAttribute('aria-selected', 'true');
  });

  it('shows what a pack adds with its digest and installs with that digest', async () => {
    show();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /Xem và cài Tên seo$/ }));
    const dialog = within(await screen.findByRole('dialog'));
    expect(await dialog.findByText('Chuyên gia SEO')).toBeInTheDocument();
    expect(dialog.getByText(DIGEST)).toBeInTheDocument();
    expect(dialog.getByText(/đánh dấu là nội dung của bên thứ ba/)).toBeInTheDocument();
    expect(dialog.queryByText('Gói có tệp mã')).toBeNull();
    await user.click(dialog.getByRole('button', { name: 'Cài đặt' }));
    await waitFor(() => expect(calls('POST /api/store/items/seo/install')).toHaveLength(1));
    expect(JSON.parse(String(calls('POST /api/store/items/seo/install')[0]?.[1]?.body))).toEqual({ sha256: DIGEST });
    expect(await screen.findByText('Đã cài "Tên seo"')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('warns about code before it is installed', async () => {
    show();
    const user = userEvent.setup();
    await screen.findByText('Tên seo');
    await kind(user, 'skill');
    await user.click(screen.getByRole('button', { name: 'Xem và cài Tên ky-nang-ma' }));
    const dialog = within(await screen.findByRole('dialog'));
    expect(await dialog.findByText('Gói có tệp mã')).toBeInTheDocument();
    expect(dialog.getByText(/TẮT/)).toBeInTheDocument();
    await user.click(dialog.getByText('1 tệp mã'));
    expect(dialog.getByText('ma/scripts/chay.py')).toBeInTheDocument();
    expect(dialog.getByText(/4 tệp không phải văn bản/)).toBeInTheDocument();
  });

  it('shows what an assistant will be told before it is installed (SEC-01)', async () => {
    show();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /Xem và cài Tên seo$/ }));
    const dialog = within(await screen.findByRole('dialog'));
    await user.click(await dialog.findByRole('button', { name: 'Xem nội dung Chuyên gia SEO' }));
    // Plain text: a tag in the pack is shown, never rendered.
    expect(await dialog.findByText('Bạn là <b>chuyên gia</b> SEO.')).toBeInTheDocument();
    const [url] = calls('GET /api/store/items/seo/content')[0] ?? [];
    expect(String(url)).toContain('path=agents%2Fseo.md');
    await user.click(dialog.getByRole('button', { name: 'Ẩn nội dung Chuyên gia SEO' }));
    expect(dialog.queryByText('Bạn là <b>chuyên gia</b> SEO.')).toBeNull();
    expect(calls('POST /api/store/items/seo/install')).toHaveLength(0);
  });

  it('shows a script of the pack before it is installed (SEC-01)', async () => {
    show();
    const user = userEvent.setup();
    await screen.findByText('Tên seo');
    await kind(user, 'skill');
    await user.click(screen.getByRole('button', { name: 'Xem và cài Tên ky-nang-ma' }));
    const dialog = within(await screen.findByRole('dialog'));
    await user.click(await dialog.findByText('1 tệp mã'));
    await user.click(dialog.getByRole('button', { name: 'Xem nội dung ma/scripts/chay.py' }));
    // A hidden character in a script is shown, not hidden (SEC-05).
    expect(await dialog.findByText('print("xin\\u{200b}chao")')).toBeInTheDocument();
    const [url] = calls('GET /api/store/items/ky-nang-ma/content')[0] ?? [];
    expect(String(url)).toContain('path=skills%2Fma%2Fscripts%2Fchay.py');
  });

  it('closes the dialog with Esc and writes nothing', async () => {
    show();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /Xem và cài Tên seo$/ }));
    await screen.findByRole('dialog');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(calls('POST /api/store/items/seo/install')).toHaveLength(0);
  });

  it('marks installed packs, offers the update and removes after asking', async () => {
    show();
    const user = userEvent.setup();
    await screen.findByText('Tên seo');
    await kind(user, 'agent');
    expect(screen.getAllByText('Đã cài')).toHaveLength(2);
    expect(screen.getByText('Có bản mới')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Cập nhật Tên co-ban-moi' })).toBeInTheDocument();
    const ask = answerConfirm(false, true);
    await user.click(screen.getByRole('button', { name: 'Gỡ Tên da-cai' }));
    expect(ask).toHaveBeenCalledTimes(1);
    expect(calls('DELETE /api/store/items/da-cai')).toHaveLength(0);
    await user.click(screen.getByRole('button', { name: 'Gỡ Tên da-cai' }));
    await waitFor(() => expect(calls('DELETE /api/store/items/da-cai')).toHaveLength(1));
    expect(await screen.findByText('Đã gỡ "Tên da-cai"')).toBeInTheDocument();
    // The question promises "Hoàn tác được": the note has the button, the last commit goes first (QA2-14).
    api.queue('POST /api/brain/revert', jsonResponse(200, { commit: 'ccc3333' }));
    api.queue('POST /api/brain/revert', jsonResponse(200, { commit: 'ddd4444' }));
    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    await waitFor(() => expect(calls('POST /api/brain/revert')).toHaveLength(2));
    expect(calls('POST /api/brain/revert').map(([, init]) => JSON.parse(String(init?.body)))).toEqual([{ sha: 'bbb2222' }, { sha: 'aaa1111' }]);
  });

  it('says when it uses the copy that ships with Eve', async () => {
    api = routedFetch({
      'GET /api/store': () =>
        jsonResponse(200, {
          source: 'bundled',
          updated: '',
          error: 'HTTP 404',
          items: ITEMS,
        }),
    });
    vi.stubGlobal('fetch', api.fn);
    show();
    const line = await screen.findByText(/Đang dùng danh mục kèm theo Eve vì chưa tải được danh mục trên mạng/);
    // The raw reason is English network text: only in the tooltip.
    expect(line).not.toHaveTextContent('HTTP 404');
    expect(line).toHaveAttribute('title', 'HTTP 404');
  });

  it('cannot open a pack that needs the online catalog while it is away', async () => {
    api = routedFetch({
      'GET /api/store': () =>
        jsonResponse(200, {
          source: 'bundled',
          updated: '',
          error: 'HTTP 404',
          items: ITEMS.map((item, i) => (i === 0 ? { ...item, online_only: true } : item)),
        }),
    });
    vi.stubGlobal('fetch', api.fn);
    show();
    expect(await screen.findByText('Cần danh mục trên mạng')).toBeInTheDocument();
    const first = ITEMS[0] as { name: { vi: string } };
    expect(screen.getByRole('button', { name: `Xem và cài ${first.name.vi}` })).toBeDisabled();
  });
});

describe('StorePage on a phone (v0.1.29)', () => {
  beforeEach(() => asPhone());

  it('a pack is a row; its details and the install button open in a sheet', async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <PhoneScreen title="Eve Store">
          <StorePage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole('button', { name: /Xem và cài Tên seo$/ }));
    const sheet = within(await screen.findByRole('dialog'));
    await user.click(await sheet.findByRole('button', { name: /^Cài/ }));
    await waitFor(() => expect(calls('POST /api/store/items/seo/install')).toHaveLength(1));
  });

  it('an installed pack still opens to be read, with nothing to install', async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <PhoneScreen title="Eve Store">
          <StorePage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole('button', { name: /^Loại/ }));
    await user.click(await within(await screen.findByRole('dialog')).findByRole('button', { name: /^Tất cả/ }));
    await user.click(await screen.findByRole('button', { name: /^Tên da-cai/ }));
    const sheet = within(await screen.findByRole('dialog', { name: 'Tên da-cai' }));
    expect(sheet.getByText('Mô tả da-cai')).toBeInTheDocument();
    expect(sheet.getByText('MIT')).toBeInTheDocument();
    expect(sheet.queryByRole('button', { name: /^Cài/ })).toBeNull();
  });
});
