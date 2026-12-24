// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The tab "Cuộc họp" of a project (v0.1.30): only its own meetings.
import { FolderLock, Mic } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';

import type { Project } from '../projects/api';
import { MeetingRows, useMeetings } from './MeetingRows';

export function ProjectMeetings({ project }: { project: Pick<Project, 'id' | 'name' | 'archived'> }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { rows, error } = useMeetings();
  const record = () => void navigate(`/meetings/new?project=${encodeURIComponent(project.id)}`);
  return (
    <div className="mt-project">
      <p className="mt-note">
        <FolderLock aria-hidden="true" />
        <span>{t('meetings.project.note')}</span>
      </p>
      {!project.archived && (
        <button type="button" className="mt-wide" onClick={record}>
          <Mic aria-hidden="true" />
          {t('meetings.record')}
        </button>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {rows && <MeetingRows rows={rows.filter((m) => m.project_id === project.id)} projects={[project]} empty={t('meetings.empty')} />}
    </div>
  );
}
