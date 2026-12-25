// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The pieces of a recording that the server has not confirmed yet (v0.1.30). They wait in the
// browser's own database (IndexedDB), so a closed tab, a crash or a dead connection loses none; each
// one is removed as soon as the server has it. Where the browser refuses the database (some private
// windows) they wait in memory only.
import { currentBrain } from '../../api';

export interface Piece {
  meeting: string;
  take: number;
  seq: number;
  /** Recorded time in this piece. */
  ms: number;
  data: Blob;
}

interface Row extends Omit<Piece, 'data'> {
  id: string;
  group: string;
  type: string;
  /** Bytes, not a Blob: older Safari loses Blobs it keeps in its database. */
  bytes: ArrayBuffer;
  /** The server has it. Only the first piece of a run stays on: without it nothing can play the rest. */
  sent: boolean;
  /** When it was recorded. */
  at: number;
}

const NAME = 'eve-meetings';
const STORE = 'pieces';
/** Nobody came back for them: as long as the server keeps a recording. */
const KEEP_MS = 30 * 86_400_000;

const groupOf = (meeting: string) => `${currentBrain() ?? ''}/${meeting}`;
const idOf = (p: Pick<Piece, 'meeting' | 'take' | 'seq'>) => `${groupOf(p.meeting)}/${p.take}/${p.seq}`;

let opening: Promise<IDBDatabase | null> | null = null;

function open(): Promise<IDBDatabase | null> {
  opening ??= new Promise((resolve) => {
    try {
      const asked = indexedDB.open(NAME, 1);
      asked.onupgradeneeded = () => {
        asked.result.createObjectStore(STORE, { keyPath: 'id' }).createIndex('group', 'group');
      };
      asked.onsuccess = () => resolve(asked.result);
      asked.onerror = () => resolve(null);
      asked.onblocked = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
  return opening;
}

/** One transaction; resolves with what the request of ``work`` found, once all of it is written. */
async function run<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T> | null): Promise<T | null> {
  const db = await open();
  if (!db) return null;
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(STORE, mode);
      const asked = work(tx.objectStore(STORE));
      tx.oncomplete = () => resolve(asked?.result ?? null);
      tx.onerror = () => resolve(null);
      tx.onabort = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

/** Keep a piece until ``forget``, the first one of a run until ``forgetAll``. */
export async function keep(piece: Piece): Promise<void> {
  const row: Row = {
    id: idOf(piece),
    group: groupOf(piece.meeting),
    meeting: piece.meeting,
    take: piece.take,
    seq: piece.seq,
    ms: piece.ms,
    type: piece.data.type,
    bytes: await piece.data.arrayBuffer(),
    sent: false,
    at: Date.now(),
  };
  await run('readwrite', (store) => store.put(row));
}

/** The server has this piece. */
export async function forget(piece: Pick<Piece, 'meeting' | 'take' | 'seq'>): Promise<void> {
  const id = idOf(piece);
  await run('readwrite', (store) => {
    if (piece.seq > 0) store.delete(id);
    else {
      const asked = store.get(id) as IDBRequest<Row | undefined>;
      asked.onsuccess = () => {
        if (asked.result) store.put({ ...asked.result, sent: true });
      };
    }
    return null;
  });
}

const rowsOf = async (meeting: string): Promise<Row[]> =>
  ((await run<Row[]>('readonly', (store) => store.index('group').getAll(groupOf(meeting)))) ?? []).sort((a, b) => a.take - b.take || a.seq - b.seq);

const pieceOf = (r: Row): Piece => ({ meeting: r.meeting, take: r.take, seq: r.seq, ms: r.ms, data: new Blob([r.bytes], { type: r.type }) });

/** What still waits for this meeting, in the order it was recorded. */
export async function waiting(meeting: string): Promise<Piece[]> {
  return (await rowsOf(meeting)).filter((r) => !r.sent).map(pieceOf);
}

/** The first pieces of its runs that the server has already. */
export async function heads(meeting: string): Promise<Piece[]> {
  return (await rowsOf(meeting)).filter((r) => r.sent).map(pieceOf);
}

/** The meetings of this Brain of which something was not sent. */
export async function leftIn(): Promise<string[]> {
  const rows = (await run<Row[]>('readonly', (store) => store.getAll())) ?? [];
  return [...new Set(rows.filter((r) => !r.sent && r.group === groupOf(r.meeting)).map((r) => r.meeting))];
}

/** The meeting is over or gone: nothing of it stays in the browser. */
export async function forgetAll(meeting: string): Promise<void> {
  await run('readwrite', (store) => {
    const asked = store.index('group').getAllKeys(groupOf(meeting));
    asked.onsuccess = () => asked.result.forEach((key) => store.delete(key));
    return null;
  });
}

/** Sound that is of no use any more goes: meetings that nobody records now (``running``) and that have
 * nothing left to send, and what is too old. */
export async function tidy(running: (meeting: string) => boolean): Promise<void> {
  await run('readwrite', (store) => {
    /** The rows of each meeting that is quiet; null once one of them still waits. */
    const quiet = new Map<string, IDBValidKey[] | null>();
    const asked = store.openCursor();
    asked.onsuccess = () => {
      const at = asked.result;
      if (!at) {
        quiet.forEach((keys) => keys?.forEach((key) => store.delete(key)));
        return;
      }
      const row = at.value as Row;
      if (!running(row.meeting)) {
        if (row.at < Date.now() - KEEP_MS) at.delete();
        else if (!row.sent) quiet.set(row.group, null);
        else if (quiet.get(row.group) !== null) quiet.set(row.group, [...(quiet.get(row.group) ?? []), at.primaryKey]);
      }
      at.continue();
    };
    return null;
  });
}
