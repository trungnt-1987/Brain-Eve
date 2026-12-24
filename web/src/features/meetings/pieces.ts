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
}

const NAME = 'eve-meetings';
const STORE = 'pieces';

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

async function run<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T>): Promise<T | null> {
  const db = await open();
  if (!db) return null;
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(STORE, mode);
      const asked = work(tx.objectStore(STORE));
      tx.oncomplete = () => resolve(asked.result);
      tx.onerror = () => resolve(null);
      tx.onabort = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

/** Keep a piece until ``forget``. */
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
  };
  await run('readwrite', (store) => store.put(row));
}

export async function forget(piece: Pick<Piece, 'meeting' | 'take' | 'seq'>): Promise<void> {
  await run('readwrite', (store) => store.delete(idOf(piece)));
}

/** What still waits for this meeting, in the order it was recorded. */
export async function waiting(meeting: string): Promise<Piece[]> {
  const rows = (await run<Row[]>('readonly', (store) => store.index('group').getAll(groupOf(meeting)))) ?? [];
  return rows
    .sort((a, b) => a.take - b.take || a.seq - b.seq)
    .map((r) => ({ meeting: r.meeting, take: r.take, seq: r.seq, ms: r.ms, data: new Blob([r.bytes], { type: r.type }) }));
}

/** The meeting is over or gone: nothing of it stays in the browser. */
export async function forgetAll(meeting: string): Promise<void> {
  for (const piece of await waiting(meeting)) await forget(piece);
}
