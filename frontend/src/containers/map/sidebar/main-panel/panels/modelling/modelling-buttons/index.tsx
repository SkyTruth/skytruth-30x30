import { ChangeEventHandler, useCallback, useRef } from 'react';

import { useQueryClient } from '@tanstack/react-query';
import type { GeoJSONObject } from '@turf/turf';
import { useAtom, useSetAtom } from 'jotai';
import { Upload } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { RxTransform } from 'react-icons/rx';

import {
  CustomLayerActions,
  CustomLayerMethods,
  customLayerEngaged,
} from '@/components/analytics/heap';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip';
import {
  MAX_CUSTOM_LAYER_SIZE,
  MAX_CUSTOM_LAYERS,
} from '@/containers/map/sidebar/layers-panel/constants';
import {
  bboxLocationAtom,
  customAreaErrorAtom,
  customLayersAtom,
  modellingAtom,
  modellingCustomLayerIdAtom,
  drawStateAtom,
} from '@/containers/map/store';
import { useSyncMapContentSettings } from '@/containers/map/sync-settings';
import { useFeatureFlag } from '@/hooks/use-feature-flag';
import { useModellingLimitMessage } from '@/hooks/use-modelling-limit-message';
import { FileTooLargeError, useUploadErrorMessage } from '@/hooks/use-upload-error-message';
import { cn } from '@/lib/classnames';
import { createCustomLayer } from '@/lib/utils/create-custom-layer';
import { CB_API_FLAG } from '@/lib/utils/fetch-modelling';
import {
  extractPolygons,
  convertFilesToGeojson,
  SHAPE_EXTENSIONS,
  supportedFileformats,
} from '@/lib/utils/file-upload';
import { getGeoJSONBoundingBox } from '@/lib/utils/geo';
import { validateGeometryForModelling } from '@/lib/utils/validate-geometry-for-modelling';
import { FCWithMessages } from '@/types';

const COMMON_BUTTON_CLASSES =
  'flex h-10 justify-between border-t border-black px- md:px-8 w-full pt-1 font-mono text-xs normal-case justify-center';

type ModellingButtonsProps = {
  className?: HTMLDivElement['className'];
};

const ModellingButtons: FCWithMessages<ModellingButtonsProps> = ({ className }) => {
  const t = useTranslations('containers.map-sidebar-main-panel');
  const getUploadErrorMessage = useUploadErrorMessage({
    maxFileSize: MAX_CUSTOM_LAYER_SIZE,
  });

  const queryClient = useQueryClient();
  const [{ tab }] = useSyncMapContentSettings();
  const [modellingState, setModelling] = useAtom(modellingAtom);
  const { status: modellingStatus } = modellingState;

  const [drawState, setDrawState] = useAtom(drawStateAtom);
  const { active, status } = drawState;

  const [customLayers, setCustomLayers] = useAtom(customLayersAtom);
  const setModellingCustomLayerId = useSetAtom(modellingCustomLayerIdAtom);
  const setBboxLocation = useSetAtom(bboxLocationAtom);
  // TODO: TECH-3876, clean up the use_cb_api feature flag so uploads are always
  // validated against cb_api
  const isCbApiActive = Boolean(useFeatureFlag(CB_API_FLAG));

  const [customAreaError, setCustomAreaError] = useAtom(customAreaErrorAtom);
  const getLimitMessage = useModellingLimitMessage();

  const uploadInputRef = useRef<HTMLInputElement | null>(null);

  const onUploadChange: ChangeEventHandler<HTMLInputElement> = useCallback(
    (event) => {
      const input = event.currentTarget;
      const files = Array.from(input.files ?? []);
      const previousDrawState = drawState;

      if (!modellingState.active) {
        setModelling((prevState) => ({ ...prevState, active: true, status: 'running' }));
      }

      void (async () => {
        if (files.length === 0) {
          return;
        }

        setCustomAreaError(null);
        setDrawState((prevState) => ({
          ...prevState,
          active: false,
          status: 'uploading',
        }));

        let totalSize = 0;
        for (const file of files) {
          totalSize += file.size;
        }

        try {
          if (totalSize > MAX_CUSTOM_LAYER_SIZE) {
            throw new FileTooLargeError();
          }

          const geojson = await convertFilesToGeojson(files);

          // Check if the geometry contains polygons for modelling
          let canBeUsedForModelling = false;
          let geometryError = null;
          try {
            extractPolygons(geojson as GeoJSONObject);
            canBeUsedForModelling = true;
          } catch (error) {
            // Layer has no polygon geometry — still added to map, just not used for modelling
            geometryError = error;
          }

          // Add full geometry as custom layer (all geometry types render on map)
          const layer = createCustomLayer(
            files[0].name,
            geojson,
            customLayers,
            canBeUsedForModelling
          );

          setCustomLayers((prev) => ({
            ...prev,
            [layer.id]: layer,
          }));

          setDrawState((prevState) => ({
            ...prevState,
            active: false,
            status: 'success',
            source: 'upload',
          }));

          const bounds = getGeoJSONBoundingBox(geojson) as [number, number, number, number];
          const fileExtension = files[0].name.split('.').pop();
          const fileType = SHAPE_EXTENSIONS.includes(fileExtension) ? 'shp' : fileExtension;

          customLayerEngaged({
            action: CustomLayerActions.Create,
            bbox: bounds,
            fileSize: totalSize / 1000000, // Convert to Mb
            fileType,
            method: CustomLayerMethods.Upload,
          });

          if (bounds) {
            setBboxLocation([...bounds]);
          }

          // Validate geometry server-side before activating modelling
          if (canBeUsedForModelling) {
            const polygonFeature = extractPolygons(geojson as GeoJSONObject).feature;
            const { valid, limitError } = await validateGeometryForModelling(
              queryClient,
              tab,
              layer.id,
              polygonFeature,
              isCbApiActive
            );

            if (!valid) {
              setCustomLayers((prev) => ({
                ...prev,
                [layer.id]: { ...prev[layer.id], canBeUsedForModelling: false },
              }));
              if (!modellingState.active) {
                setModelling({
                  active: false,
                  status: 'idle',
                  data: null,
                  errorMessage: undefined,
                });
              }
              if (limitError) {
                setCustomAreaError(getLimitMessage(limitError));
              } else if (!modellingState.active) {
                setCustomAreaError(t('invalid-geometry-for-stats'));
              }
            } else if (!modellingState.active) {
              setModellingCustomLayerId(layer.id);
            }
          } else {
            if (!modellingState.active) {
              setModelling({ active: false, status: 'idle', data: null, errorMessage: undefined });
              setCustomAreaError(geometryError ? getUploadErrorMessage(geometryError) : null);
            }
          }
        } catch (error) {
          if (!modellingState.active) {
            setModelling((prevState) => ({ ...prevState, active: true, status: 'idle' }));
          }
          setDrawState(previousDrawState);
          setCustomAreaError(getUploadErrorMessage(error));
        } finally {
          // Reset input value so uploading the same file again triggers onChange
          input.value = '';
        }
      })();
    },
    [
      t,
      tab,
      drawState,
      customLayers,
      getUploadErrorMessage,
      getLimitMessage,
      modellingState,
      queryClient,
      isCbApiActive,
      setCustomAreaError,
      setDrawState,
      setCustomLayers,
      setModellingCustomLayerId,
      setModelling,
      setBboxLocation,
    ]
  );

  const onOpenUploadPicker = useCallback(() => {
    setCustomAreaError(null);
    uploadInputRef.current?.click();
  }, [setCustomAreaError]);

  const isUploadProcessing = status === 'uploading';
  const isAtMaxLayers = Object.keys(customLayers).length >= MAX_CUSTOM_LAYERS;
  const isUploadDisabled =
    active ||
    status === 'drawing' ||
    status === 'uploading' ||
    modellingStatus === 'running' ||
    isAtMaxLayers;

  const isDrawing = active || status === 'drawing';
  const isDrawDisabled = isUploadProcessing || (!isDrawing && isAtMaxLayers);

  return (
    <div className={cn('flex w-full flex-col font-mono', className)}>
      <label htmlFor="upload-layer" className="sr-only">
        {t('upload-layer')}
      </label>
      <Input
        id="upload-layer"
        ref={uploadInputRef}
        type="file"
        multiple
        accept={supportedFileformats.map((ext) => `.${ext}`).join(',')}
        className="hidden"
        onChange={onUploadChange}
        disabled={isUploadDisabled}
        aria-describedby={customAreaError ? 'modelling-button-error' : undefined}
        aria-invalid={Boolean(customAreaError)}
      />

      <div className="flex w-full flex-col space-y-2">
        <div className="flex w-full gap-3 px-5">
          <TooltipProvider>
            <Tooltip delayDuration={0}>
              <TooltipTrigger asChild>
                <span className="w-full">
                  <Button
                    className={COMMON_BUTTON_CLASSES}
                    size="full"
                    disabled={isDrawDisabled}
                    onClick={() => {
                      setCustomAreaError(null);
                      if (isDrawing) {
                        setDrawState({ active: false, status: 'idle', source: null });
                      } else {
                        setDrawState((prevState) => ({ ...prevState, active: true }));
                      }
                    }}
                  >
                    <RxTransform className="mr-3 h-4 w-4" aria-hidden />
                    {isDrawing ? t('cancel-drawing') : t('draw-shape')}
                  </Button>
                </span>
              </TooltipTrigger>
              {isAtMaxLayers && (
                <TooltipContent>
                  {t('max-layers-reached', { max: MAX_CUSTOM_LAYERS })}
                </TooltipContent>
              )}
            </Tooltip>
          </TooltipProvider>
          <TooltipProvider>
            <Tooltip delayDuration={0}>
              <TooltipTrigger asChild>
                <span className="w-full">
                  <Button
                    className={COMMON_BUTTON_CLASSES}
                    size="full"
                    type="button"
                    onClick={onOpenUploadPicker}
                    disabled={isUploadDisabled}
                    aria-controls="upload-layer"
                  >
                    <Upload className="mr-3 h-4 w-4" aria-hidden />
                    {t('upload-layer')}
                  </Button>
                </span>
              </TooltipTrigger>
              {isAtMaxLayers && (
                <TooltipContent>
                  {t('max-layers-reached', { max: MAX_CUSTOM_LAYERS })}
                </TooltipContent>
              )}
            </Tooltip>
          </TooltipProvider>
        </div>
      </div>
      <div className="mt-2 w-full px-5">
        {customAreaError && (
          <p
            id="modelling-button-error"
            className="text-[11px] font-medium leading-4 text-error"
            role="alert"
          >
            {customAreaError}
          </p>
        )}
      </div>
    </div>
  );
};

ModellingButtons.messages = ['containers.map-sidebar-main-panel', 'services.uploads'];

export default ModellingButtons;
