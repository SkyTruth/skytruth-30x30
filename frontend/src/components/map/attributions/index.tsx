import { useEffect } from 'react';

import { useControl } from 'react-map-gl';

import { useAtomValue } from 'jotai';
import type { AttributionControl } from 'mapbox-gl';
import { useLocale, useTranslations } from 'next-intl';

import { useSyncMapLayers } from '@/containers/map/content/map/sync-settings';
import { screenshotOpenAtom } from '@/containers/map/store';
import { FCWithMessages } from '@/types';
import { useGetLayers } from '@/types/generated/layer';

const CREDITS_ID = 'map-credits';

const toLink = (url: string): string => {
  const link = document.createElement('a');
  link.href = url;
  link.textContent = url;
  return link.outerHTML;
};

const Attributions: FCWithMessages = () => {
  const t = useTranslations('components.map');
  const locale = useLocale();
  const [activeLayers] = useSyncMapLayers();
  const screenshotOpen = useAtomValue(screenshotOpenAtom);

  const layerQuery = useGetLayers(
    {
      locale,
      filters: {
        slug: {
          $in: activeLayers,
        },
      },
      populate: 'metadata',
    },
    {
      query: {
        enabled: !!activeLayers.length,
        select: ({ data }) =>
          Array.from(
            new Set(data.map(({ metadata }) => metadata?.source).filter((source) => !!source))
          ).map(toLink),
      },
    }
  );
  const credits = activeLayers.length ? layerQuery.data : undefined;

  const control = useControl(
    ({ mapLib }) =>
      new mapLib.AttributionControl({ compact: true }) as unknown as AttributionControl,
    { position: 'bottom-right' }
  );

  useEffect(() => {
    const button = control._compactButton;
    button.setAttribute('aria-label', t('map-credits'));
    button.querySelector('span')?.setAttribute('title', t('map-credits'));
    button.setAttribute('aria-controls', CREDITS_ID);
    if (!button.hasAttribute('aria-expanded')) button.setAttribute('aria-expanded', 'false');
    control._innerContainer.id = CREDITS_ID;
  }, [control, t]);

  // Update in place so an open card stays open
  useEffect(() => {
    control.options.customAttribution = credits;
    control._updateAttributions();
    control._updateEditLink();
  }, [control, credits]);

  useEffect(() => {
    if (!screenshotOpen) return;
    const containerEl = control._container;
    const wasOpen = containerEl.classList.contains('mapboxgl-compact-show');
    containerEl.classList.add('mapboxgl-compact-show', 'screenshot-capture');
    return () => {
      containerEl.classList.remove('screenshot-capture');
      if (!wasOpen) containerEl.classList.remove('mapboxgl-compact-show');
    };
  }, [control, screenshotOpen]);

  useEffect(() => {
    const openInNewTab = (event: MouseEvent) => {
      const link = (event.target as Element).closest('a');
      if (!link) return;
      event.preventDefault();
      window.open(link.href, '_blank', 'noopener,noreferrer');
    };
    control._container.addEventListener('click', openInNewTab);
    return () => control._container.removeEventListener('click', openInNewTab);
  }, [control]);

  return null;
};

Attributions.messages = ['components.map'];

export default Attributions;
