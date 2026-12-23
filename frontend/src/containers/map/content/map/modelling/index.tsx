import { FC, useEffect, useMemo } from 'react';

import { useQuery } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { useSetAtom } from 'jotai';

import { conservationStatsImpressed } from '@/components/analytics/heap';
import { modellingAtom } from '@/containers/map/store';
import { useSyncMapContentSettings } from '@/containers/map/sync-settings';
import useModellingFeature from '@/hooks/use-modelling-feature';
import { useFhpAnalysis } from '@/hooks/use-modelling-stat';
import useSeaCodes from '@/hooks/use-sea-codes';
import { fetchModelling, getModellingQueryKey } from '@/lib/utils/fetch-modelling';
import { getModellingLimitError, getModellingLimitMessage } from '@/lib/utils/modelling-limits';

const Modelling: FC = () => {
  const { feature, layerId: modellingLayerId } = useModellingFeature();
  const setModellingState = useSetAtom(modellingAtom);

  const [{ tab }] = useSyncMapContentSettings();

  const getErrorMessageKey = (req: unknown): string => {
    if (!isAxiosError(req)) return 'general-stats-error';

    const status = req.response?.status;
    const error = req.response?.data?.error as string;

    if (status === 400) {
      if (error?.includes('Invalid geometry')) return 'invalid-geometry';
      return 'invalid-geometry';
    }

    return 'general-stats-error';
  };

  const { isFetching, isSuccess, data } = useQuery(
    getModellingQueryKey(tab, modellingLayerId),
    () => fetchModelling(tab, feature),
    {
      enabled: Boolean(feature) && ['marine', 'terrestrial'].includes(tab),
      select: ({ data }) => data,
      refetchOnWindowFocus: false,
      staleTime: Infinity,
      retry: false,
      onError: (req) => {
        const limitError = getModellingLimitError(req);
        const { key, values } = limitError
          ? getModellingLimitMessage(limitError)
          : { key: getErrorMessageKey(req), values: undefined };

        setModellingState((prevState) => ({
          ...prevState,
          status: 'error',
          errorMessage: key,
          errorValues: values,
        }));
      },
    }
  );

  // On the marine tab, a shape can add only fully/highly protected area (inside an MPA that
  // isn't fully/highly protected), so wait for that analysis too and count its locations
  const fhpAnalysis = useFhpAnalysis(tab === 'marine');
  const hasLocations = data?.locations?.length > 0 || fhpAnalysis.data?.locations?.length > 0;

  const isStatsReady = isSuccess && !isFetching && !fhpAnalysis.isFetching;

  const locationCodes = useMemo(
    () => data?.locations?.map(({ code }) => code) ?? [],
    [data?.locations]
  );
  const { data: seaCodes, isFetching: isFetchingSeaCodes } = useSeaCodes(locationCodes);

  useEffect(() => {
    if (isFetching || fhpAnalysis.isFetching) {
      setModellingState((prevState) => ({ ...prevState, status: 'running' }));
    } else if (isSuccess) {
      if (hasLocations) {
        setModellingState((prevState) => ({ ...prevState, status: 'success', data }));
      } else {
        setModellingState((prevState) => ({
          ...prevState,
          status: 'error',
          errorMessage: 'no-intersection-error',
        }));
      }
    }
  }, [setModellingState, isFetching, isSuccess, data, tab, fhpAnalysis.isFetching, hasLocations]);

  useEffect(() => {
    if (!isStatsReady || isFetchingSeaCodes) return;

    if (!hasLocations) {
      conservationStatsImpressed({ countries: [], seas: [], environment: tab });
      return;
    }

    conservationStatsImpressed({
      countries: locationCodes.filter((code) => !seaCodes.has(code)),
      seas: locationCodes.filter((code) => seaCodes.has(code)),
      environment: tab,
      area: data.total_area,
    });
  }, [
    isStatsReady,
    isFetchingSeaCodes,
    hasLocations,
    locationCodes,
    seaCodes,
    tab,
    data?.total_area,
  ]);

  return null;
};

export default Modelling;
