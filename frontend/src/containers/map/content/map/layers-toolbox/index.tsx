import { useState } from 'react';

import { createPortal } from 'react-dom';
import { useControl } from 'react-map-gl';

import { useAtom, useAtomValue, useSetAtom } from 'jotai';
import { useTranslations } from 'next-intl';
import { LuChevronDown } from 'react-icons/lu';

import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible';
import Icon from '@/components/ui/icon';
import { legendOpenAtom, legendReadyAtom, screenshotOpenAtom } from '@/containers/map/store';
import LegendIcon from '@/styles/icons/legend.svg';
import { FCWithMessages } from '@/types';

import LayersLegend from './legend';

const LayersToolbox: FCWithMessages = () => {
  const t = useTranslations('containers.map');
  const screenshotOpen = useAtomValue(screenshotOpenAtom);

  const [open, setOpen] = useAtom(legendOpenAtom);
  const setLegendReady = useSetAtom(legendReadyAtom);

  const [controlEl] = useState(() => {
    const el = document.createElement('div');
    el.className = 'mapboxgl-ctrl legend-ctrl max-lg:hidden';
    return el;
  });
  useControl(() => ({ onAdd: () => controlEl, onRemove: () => controlEl.remove() }), {
    position: 'bottom-right',
  });

  return createPortal(
    <div data-screenshot="legend" data-map-overlay-panel>
      <div className="relative">
        <Collapsible className="flex flex-col items-end" open={open} onOpenChange={setOpen}>
          {!screenshotOpen && (
            <CollapsibleTrigger
              data-map-overlay-panel
              className="border border-b-0 border-black bg-white"
            >
              {open && <LuChevronDown className="mx-2 my-px h-5 w-5" aria-hidden />}
              {!open && (
                <span className="flex items-center gap-2 py-2.5 pl-3 pr-4 font-mono text-xs">
                  <Icon icon={LegendIcon} className="ml-0.5 h-5 w-5" />
                  <span className="pt-px">{t('legend')}</span>
                </span>
              )}
            </CollapsibleTrigger>
          )}
          <CollapsibleContent
            onExpandEnd={() => setLegendReady(true)}
            className="border-l border-t border-black bg-white fill-mode-none data-[state=closed]:animate-collapsible-up data-[state=open]:animate-collapsible-down"
          >
            <div className="relative max-h-[calc(100vh-15rem)] w-[25rem] overflow-y-auto border">
              <LayersLegend />
            </div>
          </CollapsibleContent>
        </Collapsible>
      </div>
    </div>,
    controlEl
  );
};

LayersToolbox.messages = ['containers.map', ...LayersLegend.messages];

export default LayersToolbox;
