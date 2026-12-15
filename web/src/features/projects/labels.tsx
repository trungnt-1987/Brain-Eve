// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Project label and filter for the global Tasks and Reminders pages (round 5, Y2).
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { listProjects, type Project } from './api';
import { ProjectTile } from './common';
import './i18n';
import './projects.css';

/** "" = every item, "none" = items outside projects, otherwise one project's id. */
export type ProjectFilterValue = string;

/** Active and archived projects by id (the trash is left out: its items are hidden). */
export function useProjectNames(enabled = true): Map<string, Project> {
  const [projects, setProjects] = useState<Map<string, Project>>(new Map());
  useEffect(() => {
    if (!enabled) return undefined;
    let active = true;
    Promise.all([listProjects('active'), listProjects('archived')])
      .then(([a, b]) => {
        if (active) setProjects(new Map([...a, ...b].map((p) => [p.id, p])));
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [enabled]);
  return projects;
}

export function matchesProject(projectId: string | null | undefined, filter: ProjectFilterValue): boolean {
  if (!filter) return true;
  if (filter === 'none') return !projectId;
  return projectId === filter;
}

export function ProjectFilter({
  projects,
  value,
  onChange,
}: {
  projects: Map<string, Project>;
  value: ProjectFilterValue;
  onChange: (value: ProjectFilterValue) => void;
}) {
  const { t } = useTranslation();
  if (projects.size === 0) return null;
  return (
    <label className="proj-filter">
      <span>{t('projects.filter.label')}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{t('projects.filter.all')}</option>
        <option value="none">{t('projects.filter.none')}</option>
        {[...projects.values()].map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </select>
    </label>
  );
}

export function ProjectLabel({ project }: { project: Project | undefined }) {
  if (!project) return null;
  return (
    <Link to={`/projects/${project.id}`} className="proj-label">
      <ProjectTile icon={project.icon} color={project.color} size="sm" />
      <span className="proj-label-name">{project.name}</span>
    </Link>
  );
}
