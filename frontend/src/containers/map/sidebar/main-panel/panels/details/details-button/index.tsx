import { MouseEvent, useCallback } from 'react';

import { useSetAtom } from 'jotai';
import { useTranslations } from 'next-intl';
import { LuArrowRight } from 'react-icons/lu';

import { Button } from '@/components/ui/button';
import { detailsTriggerAtom } from '@/containers/map/store';
import { useSyncMapContentSettings } from '@/containers/map/sync-settings';
import { cn } from '@/lib/classnames';
import { FCWithMessages } from '@/types';

type DetailsButtonProps = {
  className?: HTMLDivElement['className'];
  locationType: string;
  disabled?: boolean;
};

const DetailsButton: FCWithMessages<DetailsButtonProps> = ({
  className,
  locationType,
  disabled = false,
}) => {
  const t = useTranslations('containers.map-sidebar-main-panel');

  const [{ tab, showDetails }, setSettings] = useSyncMapContentSettings();
  const setDetailsTrigger = useSetAtom(detailsTriggerAtom);

  const handleButtonClick = useCallback(
    (event: MouseEvent<HTMLButtonElement>) => {
      if (!showDetails) setDetailsTrigger(event.currentTarget);
      setSettings((prevSettings) => ({ ...prevSettings, showDetails: !prevSettings.showDetails }));
    },
    [showDetails, setDetailsTrigger, setSettings]
  );

  return (
    <Button
      className={cn(
        {
          'flex h-10 px-5 md:px-8': true,
          'border border-black bg-orange text-black hover:bg-orange': showDetails,
          'bg-gray-600': disabled,
        },
        className
      )}
      size="full"
      data-heap="insights-table-toggle"
      onClick={handleButtonClick}
      disabled={disabled}
    >
      <span className="font-mono text-xs font-semibold normal-case">
        {tab === 'summary' && locationType === 'worldwide' && t('show-global-insights-table')}
        {tab === 'summary' &&
          (locationType === 'region' ||
            locationType === 'highseas' ||
            locationType === 'custom_region') &&
          t('show-region-insights-table')}
        {tab === 'summary' && locationType === 'sea' && t('show-body-of-water-insights-table')}
        {tab === 'summary' && locationType === 'country' && t('show-country-insights-table')}
        {tab === 'terrestrial' && t('show-terrestrial-insights-table')}
        {tab === 'marine' && t('show-marine-insights-table')}
      </span>
      <LuArrowRight className="ml-2.5 h-5 w-5" aria-hidden />
    </Button>
  );
};

DetailsButton.messages = ['containers.map-sidebar-main-panel'];

export default DetailsButton;
