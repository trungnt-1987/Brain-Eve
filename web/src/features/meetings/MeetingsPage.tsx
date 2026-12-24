// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Cuộc họp" (v0.1.30, EVE-166): the meetings of this Brain, the people who come to them and the way to
// record a new one. On a phone the bar, the tabs, the list, the button and the bottom menu stand under
// each other; nothing lies over the list.
import { ArrowLeft, Mic, Plus, Trash2, Upload } from 'lucide-react';
import { type ReactNode, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, Route, Routes, useNavigate, useSearchParams } from 'react-router';

import { fold } from '../../notes/search';
import { BarButton, PhoneHead } from '../../shell/phone/PhoneBar';
import { PhoneChips, PhonePickChip, PhoneTabs } from '../../ui/phoneKit';
import { Said } from '../../ui/Sheet';
import { useKept } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { type Meeting, restoreMeeting } from './api';
import { meetingError, type Place, placeName, useProjects } from './common';
import { MeetingPage } from './MeetingPage';
import { MeetingRows, useMeetings } from './MeetingRows';
import { Members } from './Members';
import { NewMeeting } from './NewMeeting';

type Tab = 'list' | 'members';
const TABS: readonly Tab[] = ['list', 'members'];
const ALL = 'all';
const COMMON = 'common';

export function MeetingsPage() {
  return (
    <Routes>
      <Route index element={<Home />} />
      <Route path="new" element={<NewMeeting />} />
      <Route path=":meetingId" element={<MeetingPage />} />
      <Route path="*" element={<Navigate to="/meetings" replace />} />
    </Routes>
  );
}

function Home() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const phone = usePhone();
  const navigate = useNavigate();
  const projects = useProjects();
  const tab: Tab = params.get('tab') === 'members' ? 'members' : 'list';
  const trash = tab === 'list' && params.get('view') === 'trash';
  const [query, setQuery] = useState('');
  const [adding, setAdding] = useKept('meetings.member.adding', false);
  const go = (next: Record<string, string>) => {
    setQuery('');
    setParams(next, { replace: true });
  };
  const record = () => void navigate('/meetings/new');
  const content =
    tab === 'members' ? (
      <div className={phone ? 'mt-scroll' : 'mt-page'}>
        <Members projects={projects} query={query} adding={adding} setAdding={setAdding} />
      </div>
    ) : (
      <List key={String(trash)} trash={trash} projects={projects} query={query} onRecord={record} onTrash={(on) => go(on ? { view: 'trash' } : {})} />
    );

  if (phone)
    return (
      <section className="mt-ph">
        <PhoneHead
          key={`${tab}${String(trash)}`}
          title={trash ? t('meetings.filter.trash') : undefined}
          sub={trash ? t('nav.meetings') : undefined}
          back={trash ? { label: t('meetings.back'), onClick: () => go({}) } : undefined}
          search={{ value: query, onChange: setQuery, label: t(tab === 'members' ? 'meetings.members.search' : 'meetings.search') }}
          menu={tab === 'list' && !trash ? [{ icon: Trash2, label: t('meetings.filter.trash'), onSelect: () => go({ view: 'trash' }) }] : undefined}
        >
          {!trash && (
            <BarButton
              icon={Plus}
              main
              label={t(tab === 'members' ? 'meetings.members.add' : 'meetings.new.title')}
              onClick={tab === 'members' ? () => setAdding(true) : record}
            />
          )}
        </PhoneHead>
        {!trash && (
          <PhoneTabs<Tab>
            label={t('nav.meetings')}
            value={tab}
            onChange={(id) => go(id === 'members' ? { tab: id } : {})}
            tabs={TABS.map((id) => ({ id, label: t(`meetings.tabs.${id}`) }))}
          />
        )}
        {content}
        {tab === 'list' && !trash && (
          <footer className="mt-foot">
            <button type="button" className="mt-wide" onClick={record}>
              <Mic aria-hidden="true" />
              {t('meetings.record')}
            </button>
          </footer>
        )}
      </section>
    );

  return (
    <section className="page mt-page">
      <div className="mt-toolbar">
        <div className="tabs" role="tablist" aria-label={t('nav.meetings')}>
          {TABS.map((id) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              className={tab === id ? 'on' : undefined}
              onClick={() => go(id === 'members' ? { tab: id } : {})}
            >
              {t(`meetings.tabs.${id}`)}
            </button>
          ))}
        </div>
        <span className="spacer" />
        {tab === 'members' ? (
          <button type="button" aria-haspopup="dialog" onClick={() => setAdding(true)}>
            <Plus aria-hidden="true" />
            {t('meetings.members.add')}
          </button>
        ) : (
          <>
            <button type="button" className="secondary" onClick={record}>
              <Upload aria-hidden="true" />
              {t('meetings.uploadFile')}
            </button>
            <button type="button" onClick={record}>
              <Mic aria-hidden="true" />
              {t('meetings.record')}
            </button>
          </>
        )}
      </div>
      {content}
    </section>
  );
}

function List({
  trash,
  projects,
  query,
  onRecord,
  onTrash,
}: {
  trash: boolean;
  projects: readonly Place[];
  query: string;
  onRecord: () => void;
  onTrash: (on: boolean) => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const { rows, error, setError, reload } = useMeetings(trash);
  const [place, setPlace] = useKept('meetings.place', ALL);
  const wanted = fold(query.trim());
  // Projects that hold a meeting: the others would only make the row of chips longer.
  const used = projects.filter((p) => p.id === place || rows?.some((m) => m.project_id === p.id));
  const shown = (rows ?? []).filter(
    (m) =>
      (trash || place === ALL || (place === COMMON ? m.project_id === null : m.project_id === place)) &&
      (!wanted || fold(`${m.title} ${placeName(m.project_id, projects, t)} ${m.attendees.map((a) => a.name).join(' ')}`).includes(wanted)),
  );

  async function restore(meeting: Meeting) {
    try {
      await restoreMeeting(meeting.id);
      setError(null);
    } catch (err) {
      setError(meetingError(err, t));
    }
    reload();
  }

  let filter: ReactNode;
  if (phone) {
    filter = trash ? null : (
      <PhoneChips<string>
        label={t('meetings.filter.label')}
        value={place}
        onChange={setPlace}
        chips={[
          { id: ALL, label: t('meetings.filter.all') },
          { id: COMMON, label: t('meetings.common') },
        ]}
        end={
          used.length > 0 && (
            <span className="mt-pick">
              <PhonePickChip<string>
                label={t('meetings.filter.byProject')}
                value={place === COMMON ? ALL : place}
                plain={ALL}
                options={[{ value: ALL, label: t('meetings.filter.all') }, ...used.map((p) => ({ value: p.id, label: p.name }))]}
                onChange={setPlace}
              />
            </span>
          )
        }
      />
    );
  } else if (trash) {
    filter = (
      <button type="button" className="secondary mt-back" onClick={() => onTrash(false)}>
        <ArrowLeft aria-hidden="true" />
        {t('meetings.back')}
      </button>
    );
  } else {
    filter = (
      <div className="chips" role="group" aria-label={t('meetings.filter.label')}>
        {[{ id: ALL, name: t('meetings.filter.all') }, { id: COMMON, name: t('meetings.common') }, ...used].map(({ id, name }) => (
          <button key={id} type="button" aria-pressed={place === id} onClick={() => setPlace(id)}>
            {name}
          </button>
        ))}
        <span className="spacer" />
        <button type="button" onClick={() => onTrash(true)}>
          <Trash2 aria-hidden="true" />
          {t('meetings.filter.trash')}
        </button>
      </div>
    );
  }

  const empty = wanted ? t('meetings.noMatch') : trash ? t('meetings.emptyTrash') : t('meetings.empty');
  const list = (
    <>
      {error && (
        <Said>
          <p className="error" role="alert">
            {error}
          </p>
        </Said>
      )}
      {rows === null
        ? !error && <p className="muted mt-none">{t('common.loading')}</p>
        : <MeetingRows rows={shown} projects={projects} empty={empty} onRecord={trash || wanted ? undefined : onRecord} onRestore={trash ? (m) => void restore(m) : undefined} />}
    </>
  );
  return phone ? (
    <>
      {filter}
      <div className="mt-scroll">{list}</div>
    </>
  ) : (
    <>
      {filter}
      {list}
    </>
  );
}
