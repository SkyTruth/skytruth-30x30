import { useTranslations } from 'next-intl';

import { FCWithMessages } from '@/types';

import { MAX_PERCENTAGE } from '../helpers';

type ContributionAxisProps = {
  target?: number;
};

const ContributionAxis: FCWithMessages<ContributionAxisProps> = ({ target }) => {
  const t = useTranslations('components.chart-contribution');

  const startLabel = t('percentage', { percentage: 0 });
  const endLabel = t('percentage', { percentage: MAX_PERCENTAGE });

  // Centers the target label under its marker, moving it as needed to avoid
  // overlapping the 0% and 100% labels
  const getTargetLabelOffset = (target: number) => {
    const centered = `${Math.min(target, MAX_PERCENTAGE)}cqw - 50%`;
    const smallest = `${startLabel.length + 1}ch`;
    const largest = `100cqw - ${endLabel.length + 1}ch - 100%`;

    return `clamp(${smallest}, ${centered}, ${largest})`;
  };

  return (
    <div className="relative flex justify-between text-xs [container-type:inline-size]">
      <span>{startLabel}</span>
      {target != null && (
        <span
          className="absolute left-0 whitespace-nowrap font-bold text-orange-700"
          style={{ transform: `translateX(${getTargetLabelOffset(target)})` }}
        >
          {t('target', { percentage: target })}
        </span>
      )}
      <span>{endLabel}</span>
    </div>
  );
};

ContributionAxis.messages = ['components.chart-contribution'];

export default ContributionAxis;
