// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The top bar of one section of Settings on a phone (v0.1.29): back to the list, the section's name,
// then what the section offers. A section with actions of its own draws another one, which wins.
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';

import { PhoneHead, type PhoneHeadProps } from '../../shell/phone/PhoneBar';

export function SettingsHead({ id, ...rest }: { id: string } & Pick<PhoneHeadProps, 'children' | 'menu' | 'search' | 'noHelp'>) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  return (
    <PhoneHead
      title={t(`settings.sections.${id}`)}
      sub={t('nav.settings')}
      back={{ label: t('settings.sections.back'), onClick: () => navigate('/settings') }}
      bell={false}
      partOnly
      {...rest}
    />
  );
}
