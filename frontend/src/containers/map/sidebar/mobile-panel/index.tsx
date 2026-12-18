import { useId, useState } from 'react';

import { useAtom, useAtomValue } from 'jotai';
import { useTranslations } from 'next-intl';
import { LuChevronDown, LuChevronLeft, LuChevronUp } from 'react-icons/lu';

import { Button } from '@/components/ui/button';
import Icon from '@/components/ui/icon';
import LayersLegend from '@/containers/map/content/map/layers-toolbox/legend';
import { mapButtonsSizeAtom, MobilePanelSize, mobilePanelSizeAtom } from '@/containers/map/store';
import { useSyncMapContentSettings } from '@/containers/map/sync-settings';
import { cn } from '@/lib/classnames';
import LayersIcon from '@/styles/icons/layers.svg';
import LegendIcon from '@/styles/icons/legend.svg';
import { FCWithMessages } from '@/types';

import LayersPanel from '../layers-panel';
import MainPanel from '../main-panel/panels';

const PANEL_SIZES: MobilePanelSize[] = ['collapsed', 'split', 'expanded'];

type PanelView = 'main' | 'layers' | 'legend';

const TOOLBAR_BUTTON_CLASSES = 'h-full border-0 !py-3 font-mono text-xs font-normal normal-case';
const DISABLED_CLASSES = 'aria-disabled:cursor-default aria-disabled:opacity-50';

/**
 * Below the `lg` breakpoint, the panels stack under the map. The main panel, layers panel, and
 * legend are displayed in the same section, and the toolbar resizes it.
 */
const MobilePanel: FCWithMessages = () => {
  const t = useTranslations('containers.map-sidebar');

  const [{ showDetails }] = useSyncMapContentSettings();

  const mapButtonsSize = useAtomValue(mapButtonsSizeAtom);
  const [size, setSize] = useAtom(mobilePanelSizeAtom);
  const [view, setView] = useState<PanelView>('main');

  const viewIds = { main: useId(), layers: useId(), legend: useId() };

  const sizeIndex = PANEL_SIZES.indexOf(size);
  const isCollapsed = size === 'collapsed';
  const canExpand = sizeIndex < PANEL_SIZES.length - 1;
  const canCollapse = sizeIndex > 0;

  const toggleView = (toggledView: PanelView) => {
    setView(view === toggledView ? 'main' : toggledView);
    if (isCollapsed) setSize('split');
  };

  const viewButtons = [
    { view: 'layers', icon: LayersIcon, label: t('map-layers'), closeLabel: t('close-layers') },
    { view: 'legend', icon: LegendIcon, label: t('legend'), closeLabel: t('close-legend') },
  ] as const;

  return (
    <section
      aria-label={t('map-panel')}
      className={cn(
        'flex shrink-0 flex-col overflow-hidden border-t border-black bg-white lg:hidden',
        { 'h-1/2': size === 'split', hidden: showDetails }
      )}
      style={
        size === 'expanded' ? { height: `calc(100% - ${mapButtonsSize.height}px)` } : undefined
      }
    >
      <div className="flex h-10 shrink-0 items-stretch justify-between border-b border-black">
        <div className="flex">
          {viewButtons.map((button) => (
            <Button
              key={button.view}
              type="button"
              variant="white"
              className={cn(TOOLBAR_BUTTON_CLASSES, 'border-r px-3')}
              aria-expanded={view === button.view && !isCollapsed}
              aria-controls={viewIds[button.view]}
              onClick={() => toggleView(button.view)}
            >
              {view === button.view ? (
                <>
                  <LuChevronLeft className="-ml-1 h-5 w-5" aria-hidden />
                  <span className="pl-2">{button.closeLabel}</span>
                </>
              ) : (
                <>
                  <Icon icon={button.icon} className="h-4 w-4 pb-px" />
                  <span className="pl-3">{button.label}</span>
                </>
              )}
            </Button>
          ))}
        </div>
        <div className="flex">
          <Button
            type="button"
            variant="white"
            className={cn(TOOLBAR_BUTTON_CLASSES, DISABLED_CLASSES, 'border-l px-2')}
            aria-disabled={!canExpand}
            onClick={() => canExpand && setSize(PANEL_SIZES[sizeIndex + 1])}
          >
            <LuChevronUp className="h-5 w-5" aria-hidden />
            <span className="sr-only">{t('expand-panel')}</span>
          </Button>
          <Button
            type="button"
            variant="white"
            className={cn(TOOLBAR_BUTTON_CLASSES, DISABLED_CLASSES, 'border-l px-2')}
            aria-disabled={!canCollapse}
            onClick={() => canCollapse && setSize(PANEL_SIZES[sizeIndex - 1])}
          >
            <LuChevronDown className="h-5 w-5" aria-hidden />
            <span className="sr-only">{t('collapse-panel')}</span>
          </Button>
        </div>
      </div>
      <div
        id={viewIds.main}
        className={cn('min-h-0 flex-grow', { hidden: isCollapsed || view !== 'main' })}
      >
        <MainPanel />
      </div>
      {view === 'layers' && (
        <div id={viewIds.layers} className={cn('min-h-0 flex-grow', { hidden: isCollapsed })}>
          <LayersPanel />
        </div>
      )}
      {view === 'legend' && (
        <div
          id={viewIds.legend}
          className={cn('min-h-0 flex-grow overflow-y-auto', { hidden: isCollapsed })}
        >
          <LayersLegend />
        </div>
      )}
    </section>
  );
};

MobilePanel.messages = [
  'containers.map-sidebar',
  ...MainPanel.messages,
  ...LayersPanel.messages,
  ...LayersLegend.messages,
];

export default MobilePanel;
