import { useEffect, useMemo, useState } from 'react';

import { useMap } from 'react-map-gl';

import { useLocale } from 'next-intl';

import TooltipButton from '@/components/tooltip-button';
import Icon from '@/components/ui/icon';
import BoundariesPopup from '@/containers/map/content/map/popup/boundaries';
import GenericPopup from '@/containers/map/content/map/popup/generic';
import ProtectedAreaPopup from '@/containers/map/content/map/popup/protected-area';
import useResolvedParamsConfig from '@/hooks/use-resolved-params-config';
import { cn } from '@/lib/classnames';
import CircleWithDashedStrokeIcon from '@/styles/icons/circle-with-dashed-stroke.svg';
import CircleWithFillIcon from '@/styles/icons/circle-with-fill.svg';
import CircleWithSolidFillIcon from '@/styles/icons/circle-with-solid-fill.svg';
import CircleWithoutFillIcon from '@/styles/icons/circle-without-fill.svg';
// TECH-2956: Clean up the old establishment stage icons (designated, implemented, managed and
// proposed .svg files) once the ees layer is removed
import EstablishmentDesignatedIcon from '@/styles/icons/designated.svg';
import EstablishmentImplementedIcon from '@/styles/icons/implemented.svg';
import EstablishmentManagedIcon from '@/styles/icons/managed.svg';
import MPAtlasDesignated from '@/styles/icons/mpatlas-designated.svg';
import MPAtlasProposed from '@/styles/icons/mpatlas-proposed.svg';
import EstablishmentProposedIcon from '@/styles/icons/proposed.svg';
import { FCWithMessages } from '@/types';
import { LayerTyped, ParamsConfig } from '@/types/layers';

export interface LegendItemsProps {
  config: LayerTyped['legend_config'];
  paramsConfig: ParamsConfig;
}

const ICONS_MAPPING = {
  'circle-with-fill': CircleWithFillIcon,
  'circle-with-solid-fill': CircleWithSolidFillIcon,
  'circle-without-fill': CircleWithoutFillIcon,
  'circle-with-dashed-stroke': CircleWithDashedStrokeIcon,
  // Older name for the dashed icon, still used in CMS legend configs.
  'circle-with-dotted-red-stroke': CircleWithDashedStrokeIcon,
  // TECH-2956: Clean up the establishment-* entries
  'establishment-proposed': EstablishmentProposedIcon,
  'establishment-managed': EstablishmentManagedIcon,
  'establishment-designated': EstablishmentDesignatedIcon,
  'establishment-implemented': EstablishmentImplementedIcon,
  'mpatlas-designated': MPAtlasDesignated,
  'mpatlas-proposed': MPAtlasProposed,
};

// The old dashed icon name keeps its original red outline.
const DEFAULT_STROKE_COLORS: Record<string, string> = {
  'circle-with-dotted-red-stroke': '#D70700',
};

const LegendItem: FCWithMessages<LegendItemsProps> = ({ config, paramsConfig }) => {
  const locale = useLocale();
  const { current: map } = useMap();

  const [zoom, setZoom] = useState(map?.getZoom() ?? 1);

  const resolvedParamsConfigParams = useMemo(
    () => ({
      locale,
      zoom,
    }),
    [locale, zoom]
  );

  const resolvedParamsConfig = useResolvedParamsConfig(paramsConfig, resolvedParamsConfigParams);

  const dynamicLegendConfig = useMemo(
    () =>
      resolvedParamsConfig?.find(({ key }) => key === 'legend_config')?.default as
        | LayerTyped['legend_config']['items']
        | undefined,
    [resolvedParamsConfig]
  );

  useEffect(() => {
    const onZoom = () => {
      setZoom(map.getZoom());
    };

    map.on('zoomend', onZoom);

    return () => {
      map.off('zoomend', onZoom);
    };
  }, [map, setZoom]);

  const { type } = config ?? {};
  let { items } = config ?? {};
  items = dynamicLegendConfig ?? items;

  switch (type) {
    case 'basic':
      return (
        <ul className="flex w-full flex-col">
          {items.map(({ value, color, description, divider_after }) => (
            <li
              key={`${value}`}
              className={cn('flex items-start space-x-2 p-1 text-xs', {
                'mb-1 mr-[7px] border-b border-gray-300 pb-2': divider_after,
              })}
            >
              <div
                className={'h-[18px] w-[18px] shrink-0 rounded-full'}
                style={{
                  backgroundColor: color,
                }}
              />
              <span className="text-xs">
                <span className="font-mono">{value}</span>
                {description && <TooltipButton className="align-bottom" text={description} />}
              </span>
            </li>
          ))}
        </ul>
      );

    case 'icon':
      return (
        <ul className="flex w-full flex-col">
          {items.map(
            ({ value, icon, description, color, fill_opacity, stroke_color, divider_after }) => (
              <li
                key={`${value}`}
                className={cn('flex items-start space-x-2 p-1', {
                  'mb-1 mr-[7px] border-b border-gray-300 pb-2': divider_after,
                })}
              >
                <span className="h-[18px] w-[18px] shrink-0">
                  <Icon
                    icon={ICONS_MAPPING[icon]}
                    className={cn({
                      'h-full w-full': true,
                      // TECH-2956: Clean up
                      'rounded-full border border-black': icon.startsWith('establishment'),
                    })}
                    style={{
                      color,
                      '--legend-fill-opacity': fill_opacity,
                      '--legend-stroke-color': stroke_color ?? DEFAULT_STROKE_COLORS[icon],
                    }}
                  />
                </span>
                <span className="text-xs">
                  <span className="font-mono">{value}</span>
                  {description && <TooltipButton className="align-bottom" text={description} />}
                </span>
              </li>
            )
          )}
        </ul>
      );

    case 'choropleth':
      return (
        <>
          <ul className="flex w-full">
            {items.map(({ color }, index) => (
              <li
                key={`${color}`}
                className="relative h-3 flex-shrink-0"
                style={{
                  width: `${100 / items.length}%`,
                  backgroundColor:
                    index === 0 &&
                    (color.toLowerCase() === '#fff' || color.toLowerCase() === '#ffffff')
                      ? (items[index + 1]?.color ?? color)
                      : color,
                }}
              >
                {index === 0 &&
                  (color.toLowerCase() === '#fff' || color.toLowerCase() === '#ffffff') && (
                    <div className="absolute inset-px bg-white" />
                  )}
              </li>
            ))}
          </ul>

          <ul className="mt-1 flex w-full">
            {items.map(({ color, value }, index) => (
              <li
                key={`${color}`}
                className={cn({
                  'flex flex-shrink-0 justify-center font-mono text-xs': true,
                  'justify-start': index === 0,
                  'justify-end': index + 1 === items.length,
                })}
                style={{
                  width: `${100 / items.length}%`,
                }}
              >
                {value}
              </li>
            ))}
          </ul>
        </>
      );

    case 'gradient':
      return (
        <>
          <div
            className="flex h-2 w-full"
            style={{
              backgroundImage: `linear-gradient(to right, ${items.map((i) => i.color).join(',')})`,
            }}
          />

          <ul className="mt-1 flex w-full justify-between">
            {items
              .filter(({ value }) => typeof value !== 'undefined' && value !== null)
              .map(({ value }) => (
                <li key={`${value}`} className="flex-shrink-0 text-xs">
                  {value}
                </li>
              ))}
          </ul>
        </>
      );
    default:
      return null;
  }
};

LegendItem.messages = [
  // Imported by `parseConfig`
  ...GenericPopup.messages,
  ...ProtectedAreaPopup.messages,
  ...BoundariesPopup.messages,
];

export default LegendItem;
