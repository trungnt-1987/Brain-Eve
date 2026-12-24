// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The parts the phone screens are built from (v0.1.29).
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { KeyRound } from 'lucide-react';
import { useState } from 'react';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../i18n';
import { setConfirmHandler } from './confirm';
import {
  NameSheet,
  PhoneAdd,
  PhoneChips,
  PhoneFacts,
  PhoneFold,
  PhoneItem,
  PhonePickChip,
  PhoneSelect,
  PhoneSwitch,
  PhoneTabs,
  PhoneTile,
  PhoneWarn,
  usePart,
} from './phoneKit';
import { asTurningPhone } from '../test-phone';
import { answerConfirm } from '../test-utils';
import { useLongPress } from './useLongPress';
import { usePhone } from './usePhone';

beforeEach(async () => {
  await i18n.changeLanguage('vi');
});
afterEach(() => vi.useRealTimers());

describe('phone rows', () => {
  it('a row opens on its text and keeps its menu behind "⋯", the red one last', async () => {
    const user = userEvent.setup();
    const open = vi.fn();
    const remove = vi.fn();
    render(
      <ul>
        <PhoneItem icon={KeyRound} title="Khoá dự phòng" sub="Đang dùng" onOpen={open} menu={[{ label: 'Sửa', onSelect: open }, '-', { label: 'Xoá', danger: true, onSelect: remove }]} />
      </ul>,
    );
    await user.click(screen.getByRole('button', { name: /^Khoá dự phòng/ }));
    expect(open).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole('button', { name: 'Thao tác khác: Khoá dự phòng' }));
    const rows = within(screen.getByRole('dialog', { name: 'Khoá dự phòng' })).getAllByRole('button');
    expect(rows.at(-1)).toHaveTextContent('Xoá');
    await user.click(rows.at(-1) as HTMLElement);
    expect(remove).toHaveBeenCalledTimes(1);
  });

  it('a row without anything to open is plain text; a link row goes to its screen', () => {
    render(
      <MemoryRouter>
        <ul>
          <PhoneItem title="Chỉ đọc" />
          <PhoneItem title="Tự học" to="/learning" go />
        </ul>
      </MemoryRouter>,
    );
    expect(screen.queryByRole('button')).toBeNull();
    expect(screen.getByRole('link', { name: 'Tự học' })).toHaveAttribute('href', '/learning');
  });

  it('PhoneFold opens its form in a sheet and hands it the way to close', async () => {
    const user = userEvent.setup();
    render(
      <ul>
        <PhoneFold title="Nhập tay" value="Chưa có">
          {(close) => (
            <button type="button" onClick={close}>
              Lưu
            </button>
          )}
        </PhoneFold>
      </ul>,
    );
    expect(screen.queryByRole('button', { name: 'Lưu' })).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Nhập tay' }));
    await user.click(within(screen.getByRole('dialog', { name: 'Nhập tay' })).getByRole('button', { name: 'Lưu' }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('PhoneFold asks for text not saved yet and tells the screen that it was dropped', async () => {
    const user = userEvent.setup();
    const answers = [false, true];
    setConfirmHandler(() => Promise.resolve(answers.shift() ?? false));
    const leave = vi.fn();
    render(
      <ul>
        <PhoneFold title="Mục tiêu" unsaved onLeave={leave}>
          <p>Đang gõ</p>
        </PhoneFold>
      </ul>,
    );
    await user.click(screen.getByRole('button', { name: 'Mục tiêu' }));
    await user.keyboard('{Escape}');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(leave).not.toHaveBeenCalled();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(leave).toHaveBeenCalledOnce();
    setConfirmHandler(null);
  });

  it('PhoneSelect tells the choice in force and answers only a change', async () => {
    const user = userEvent.setup();
    const change = vi.fn();
    const options = [
      { value: 'vi', label: 'Tiếng Việt' },
      { value: 'en', label: 'English' },
    ];
    render(
      <ul>
        <PhoneSelect title="Ngôn ngữ" value="vi" options={options} onChange={change} note="Áp dụng ngay." />
      </ul>,
    );
    const row = screen.getByRole('button', { name: 'Ngôn ngữ' });
    expect(row.closest('li')).toHaveTextContent('Tiếng Việt');
    await user.click(row);
    expect(screen.getByRole('button', { name: 'Tiếng Việt' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('Áp dụng ngay.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Tiếng Việt' }));
    expect(change).not.toHaveBeenCalled();
    await user.click(row);
    await user.click(screen.getByRole('button', { name: 'English' }));
    expect(change).toHaveBeenCalledWith('en');
  });

  it('PhoneWarn keeps one line and shows what to do in a sheet', async () => {
    const user = userEvent.setup();
    render(
      <PhoneWarn text="Chưa nhận tin">
        <p>Bật lại chế độ tự lấy tin.</p>
      </PhoneWarn>,
    );
    expect(screen.getByRole('status')).toHaveTextContent('Chưa nhận tin');
    expect(screen.queryByText('Bật lại chế độ tự lấy tin.')).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Xem: Chưa nhận tin' }));
    expect(screen.getByText('Bật lại chế độ tự lấy tin.')).toBeInTheDocument();
  });

  it('PhoneFacts pairs names and values', () => {
    render(<PhoneFacts facts={[['Đã nhận', '128']]} />);
    expect(screen.getByRole('term')).toHaveTextContent('Đã nhận');
    expect(screen.getByRole('definition')).toHaveTextContent('128');
  });
});

describe('phone choices', () => {
  it('tabs, chips, tiles and the switch say what is on', async () => {
    const user = userEvent.setup();
    const change = vi.fn();
    render(
      <>
        <PhoneTabs label="Phần" value="mine" onChange={change} tabs={[{ id: 'mine', label: 'Đang kết nối', count: 0 }, { id: 'library', label: 'Thư viện', count: 0, alert: true }]} />
        <PhoneChips label="Lọc" value="all" onChange={change} chips={[{ id: 'all', label: 'Tất cả', count: 7 }, { id: 'you', label: 'Cần bạn', count: 2 }]} />
        <PhoneTile icon={KeyRound} label="Cập nhật" dot="có bản mới" onOpen={() => change('tile')} />
        <PhoneSwitch label="Bật kênh" checked={false} onChange={change} />
      </>,
    );
    expect(screen.getByRole('tab', { name: 'Đang kết nối 0' })).toHaveAttribute('aria-selected', 'true');
    // Nothing waits: no red 0.
    expect(screen.getByRole('tab', { name: 'Thư viện' })).toHaveAttribute('aria-selected', 'false');
    expect(screen.getByRole('button', { name: /^Tất cả/ })).toHaveAttribute('aria-pressed', 'true');
    await user.click(screen.getByRole('button', { name: /^Cần bạn/ }));
    await user.click(screen.getByRole('button', { name: 'Cập nhật (có bản mới)' }));
    await user.click(screen.getByRole('switch', { name: 'Bật kênh' }));
    expect(change.mock.calls.map((c) => c[0] as unknown)).toEqual(['you', 'tile', true]);
  });

  it('a chip that holds one choice opens its list', async () => {
    const user = userEvent.setup();
    const change = vi.fn();
    render(<PhonePickChip label="Nhãn" value="" plain="" onChange={change} options={[{ value: '', label: 'Mọi nhãn' }, { value: 'mang', label: 'mạng' }]} />);
    await user.click(screen.getByRole('button', { name: 'Nhãn: Mọi nhãn' }));
    await user.click(screen.getByRole('button', { name: 'mạng' }));
    expect(change).toHaveBeenCalledWith('mang');
  });

  it('PhoneAdd sends a line that is not empty and clears it', async () => {
    const user = userEvent.setup();
    const add = vi.fn();
    function Box() {
      const [text, setText] = useState('');
      return <PhoneAdd label="Thêm việc" max={300} text={text} onText={setText} onAdd={add} />;
    }
    render(<Box />);
    const field = screen.getByRole('textbox', { name: 'Thêm việc' });
    await user.type(field, '   {Enter}');
    expect(add).not.toHaveBeenCalled();
    await user.type(field, 'Gọi khách{Enter}');
    expect(add).toHaveBeenCalledWith('Gọi khách');
    expect(field).toHaveValue('');
  });

  it('NameSheet saves a trimmed name and never an empty one', async () => {
    const user = userEvent.setup();
    const save = vi.fn();
    render(<NameSheet title="Đổi tên" label="Tên" start="Cũ" max={60} action="Lưu" onSave={save} onClose={vi.fn()} />);
    const field = screen.getByLabelText('Tên');
    await user.clear(field);
    expect(screen.getByRole('button', { name: 'Lưu' })).toBeDisabled();
    await user.type(field, '  Mới ');
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    expect(save).toHaveBeenCalledWith('Mới');
  });

  it('NameSheet sends a name once, and asks for it again only when it was not taken', async () => {
    const user = userEvent.setup();
    const close = vi.fn();
    const ask = answerConfirm(false);
    let answer: () => void = () => undefined;
    const save = vi.fn(() => new Promise<void>((done) => (answer = done)));
    render(<NameSheet title="Đổi tên" label="Tên" start="Cũ" max={60} action="Lưu" onSave={save} onClose={close} />);
    await user.type(screen.getByLabelText('Tên'), ' hơn{Enter}');
    expect(screen.getByRole('button', { name: 'Lưu' })).toBeDisabled();
    await user.type(screen.getByLabelText('Tên'), '{Enter}');
    expect(save).toHaveBeenCalledOnce();
    // On its way: closing loses nothing.
    await user.keyboard('{Escape}');
    expect(close).toHaveBeenCalledOnce();
    expect(ask).not.toHaveBeenCalled();
    await act(async () => answer());
    expect(screen.getByRole('button', { name: 'Lưu' })).toBeEnabled();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(ask).toHaveBeenCalledOnce());
    expect(close).toHaveBeenCalledOnce();
  });

  it('PhoneFold with a name of its own: of two rows with one title only the open one comes back', async () => {
    const turn = asTurningPhone();
    const user = userEvent.setup();
    function Rows() {
      const phone = usePhone();
      return phone ? (
        <ul>
          <PhoneFold name="test.5" title="Xin chạy công cụ">
            <p>Yêu cầu 5</p>
          </PhoneFold>
          <PhoneFold name="test.6" title="Xin chạy công cụ">
            <p>Yêu cầu 6</p>
          </PhoneFold>
        </ul>
      ) : null;
    }
    render(<Rows />);
    await user.click(screen.getAllByRole('button', { name: 'Xin chạy công cụ' })[0] as HTMLElement);
    turn(false);
    turn(true);
    expect(screen.getByText('Yêu cầu 5')).toBeInTheDocument();
    expect(screen.queryByText('Yêu cầu 6')).toBeNull();
    vi.unstubAllGlobals();
  });

  it('PhoneFold: an answer that comes late does not close the sheet opened since', async () => {
    const user = userEvent.setup();
    const answers: (() => void)[] = [];
    render(
      <ul>
        <PhoneFold title="Tên dự án">
          {(close) => (
            <button type="button" onClick={() => answers.push(close)}>
              Lưu
            </button>
          )}
        </PhoneFold>
      </ul>,
    );
    const row = () => screen.getAllByRole('button', { name: 'Tên dự án' })[0] as HTMLElement;
    await user.click(row());
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
    await user.click(row());
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    act(() => answers[0]?.());
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    act(() => answers[1]?.());
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('usePart shows a long list a part at a time', async () => {
    const user = userEvent.setup();
    function Long() {
      const { part, more } = usePart(Array.from({ length: 5 }, (_, i) => i), 2);
      return (
        <>
          <ul>
            {part.map((i) => (
              <li key={i}>{i}</li>
            ))}
          </ul>
          {more}
        </>
      );
    }
    render(<Long />);
    expect(screen.getAllByRole('listitem')).toHaveLength(2);
    await user.click(screen.getByRole('button', { name: 'Xem thêm 2' }));
    expect(screen.getAllByRole('listitem')).toHaveLength(4);
    await user.click(screen.getByRole('button', { name: 'Xem thêm 1' }));
    expect(screen.queryByRole('button')).toBeNull();
  });
});

describe('useLongPress', () => {
  function Row({ onHold, onOpen }: { onHold: () => void; onOpen: () => void }) {
    const press = useLongPress();
    const [n, setN] = useState(0);
    return (
      <button type="button" {...press(onHold)} onClick={() => { setN(n + 1); onOpen(); }}>
        Dòng
      </button>
    );
  }

  it('holding opens the actions and swallows the click that follows; moving is scrolling', () => {
    vi.useFakeTimers();
    const hold = vi.fn();
    const open = vi.fn();
    render(<Row onHold={hold} onOpen={open} />);
    const row = screen.getByRole('button', { name: 'Dòng' });
    fireEvent.pointerDown(row, { pointerType: 'touch', clientX: 10, clientY: 10 });
    act(() => void vi.advanceTimersByTime(500));
    expect(hold).toHaveBeenCalledTimes(1);
    fireEvent.pointerUp(row);
    fireEvent.click(row);
    expect(open).not.toHaveBeenCalled();
    fireEvent.pointerDown(row, { pointerType: 'touch', clientX: 10, clientY: 10 });
    fireEvent.pointerMove(row, { clientX: 10, clientY: 60 });
    act(() => void vi.advanceTimersByTime(500));
    expect(hold).toHaveBeenCalledTimes(1);
    fireEvent.click(row);
    expect(open).toHaveBeenCalledTimes(1);
  });

  it('a right click does the same as holding', () => {
    const hold = vi.fn();
    render(<Row onHold={hold} onOpen={vi.fn()} />);
    fireEvent.contextMenu(screen.getByRole('button', { name: 'Dòng' }));
    expect(hold).toHaveBeenCalledTimes(1);
  });
});
