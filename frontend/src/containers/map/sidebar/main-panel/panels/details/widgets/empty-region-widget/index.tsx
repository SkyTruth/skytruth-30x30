import { PlusCircle } from 'lucide-react';
import { useTranslations } from 'next-intl';

import Icon from '@/components/ui/icon';
import Widget from '@/components/widget';
import { useFeatureFlag } from '@/hooks/use-feature-flag';
import MagnifyingGlassIcon from '@/styles/icons/magnifying-glass.svg';
import { FCWithMessages } from '@/types';

const EmptyRegionWidget: FCWithMessages = () => {
  const t = useTranslations('containers.map-sidebar-main-panel');
  // TECH-3764: Clean up
  const isIhoActive = useFeatureFlag('is_iho_active');

  return (
    <Widget
      title={isIhoActive ? t('add-country-or-sea-custom-region') : t('add-country-custom-region')}
      className="text-left md:px-7"
      noData
      noDataMessage={
        <span className="text-left text-sm">
          {t.rich(isIhoActive ? 'empty-custom-region-with-seas' : 'empty-custom-region', {
            addIcon: () => <PlusCircle className="inline h-4 w-4 pb-px" />,
            searchIcon: () => <Icon icon={MagnifyingGlassIcon} className="inline h-4 w-4 pb-px" />,
          })}
        </span>
      }
      noDataClassName="text-left"
    />
  );
};

EmptyRegionWidget.messages = ['containers.map-sidebar-main-panel'];

export default EmptyRegionWidget;
