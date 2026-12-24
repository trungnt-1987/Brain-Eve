// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The chat screen on a phone (v0.1.29): the head of the conversation goes to the top bar (its title,
// the Model that answers, the history, a new chat, "⋯"), and the two columns of a computer open as
// sheets. On the Trợ lý page the bar names the assistant and its line opens the list of assistants.
import { Cpu, Folder, History, Info, Settings2, SquarePen } from 'lucide-react';
import { type ReactNode, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { Conversation } from '../api';
import type { Project } from '../features/projects/api';
import { BarButton, PhoneHead } from '../shell/phone/PhoneBar';
import { Sheet, type SheetEntry } from '../ui/Sheet';
import type { ComposerToolsProps } from './ComposerTools';
import { ModelName, ModelSheet, useModelName } from './ModelSheet';
import { useChatRows } from './phone';
import type { RowAction } from './RowMenu';

/** What a phone opens of an assistant's own column. */
export type PersonaTab = 'history' | 'settings';

/** The Trợ lý page around the chat: whose chat it is and the names of its two columns. */
export interface PersonaBar {
  title: string;
  /** The line under the name, which opens the list of assistants. */
  sub: string;
  listTitle: string;
  /** Back to the page the list has of its own (v0.1.31). */
  back: { label: string; onClick: () => void };
  sideTitle: string;
  /** Eve Core and assistants have settings of their own; a workflow has its steps. */
  settings?: string;
  /** The side sheet was closed (a form for a new assistant is given up). */
  onSideClose?: () => void;
}

interface Props {
  persona?: PersonaBar;
  chat: Conversation | null;
  project: Project | undefined;
  projects: readonly Project[];
  busy: boolean;
  /** The two columns of the computer layout. */
  list: ReactNode;
  side: ReactNode;
  panel: 'list' | 'side' | null;
  onPanel: (panel: 'list' | 'side' | null, tab?: PersonaTab) => void;
  onNew: () => void;
  onAction: (chat: Conversation, action: Exclude<RowAction, { type: 'rename' }>) => void;
  onRename: (chat: Conversation, title: string) => Promise<boolean>;
  /** Null where there is no Model to pick (a workflow runs on its assistants' own). */
  model: ComposerToolsProps | null;
}

export function ChatPhoneBar({ persona, chat, project, projects, busy, list, side, panel, onPanel, onNew, onAction, onRename, model }: Props) {
  const { t } = useTranslation();
  const [picking, setPicking] = useState(false);
  const { rows, sheets } = useChatRows({ name: 'bar', projects, busy, onAction, onRename });
  const { name: modelName } = useModelName(model ?? { providers: [], defaultProvider: '', provider: '', model: '' });
  const title = chat ? chat.title || t('chat.untitled') : t('chat.new');

  const menu: SheetEntry[] = [];
  if (persona) {
    if (model) menu.push({ icon: Cpu, label: t('chat.phone.modelIs', { name: modelName }), onSelect: () => setPicking(true) });
    if (persona.settings) menu.push({ icon: Settings2, label: persona.settings, onSelect: () => onPanel('side', 'settings') });
  } else menu.push({ icon: Info, label: t('chat.phone.using'), onSelect: () => onPanel('side') });
  if (project) menu.push({ icon: Folder, label: t('chat.phone.projectIs', { name: project.name }), to: `/projects/${project.id}` });
  if (chat) menu.push('-', ...rows(chat));

  return (
    <>
      <PhoneHead
        title={persona ? persona.title : title}
        sub={persona ? persona.sub : model && <ModelName {...model} />}
        subLabel={persona ? persona.listTitle : `${t('chat.phone.model')}: ${modelName}`}
        onSub={() => (persona ? onPanel('list') : setPicking(true))}
        menu={menu}
        menuTitle={persona && !chat ? persona.title : title}
        noHelp
        back={persona?.back}
        bell={!persona}
      >
        <BarButton
          icon={History}
          label={t('chat.history')}
          aria-haspopup="dialog"
          onClick={() => (persona ? onPanel('side', 'history') : onPanel('list'))}
        />
        <BarButton icon={SquarePen} label={t('chat.new')} disabled={busy} onClick={onNew} />
      </PhoneHead>
      {panel === 'list' && (
        <Sheet title={persona ? persona.listTitle : t('chat.history')} tall className="cx-sheet" onClose={() => onPanel(null)}>
          {list}
        </Sheet>
      )}
      {panel === 'side' && (
        <Sheet
          title={persona ? persona.sideTitle : t('chat.phone.using')}
          tall
          className="cx-sheet"
          onClose={() => {
            onPanel(null);
            persona?.onSideClose?.();
          }}
        >
          {side}
        </Sheet>
      )}
      {picking && model && <ModelSheet {...model} onClose={() => setPicking(false)} />}
      {sheets}
    </>
  );
}
