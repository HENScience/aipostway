import { useEffect, useState } from 'react';
import { fetchPlans } from './api';
import { FALLBACK_PLANS } from './content';
import type { Plan } from './api';

/** 价格方案优先从后端 MySQL 读取，接口不可用时回退到内置方案。 */
export function usePlans(): Plan[] {
  const [plans, setPlans] = useState<Plan[]>(FALLBACK_PLANS);

  useEffect(() => {
    let mounted = true;
    void fetchPlans(FALLBACK_PLANS).then((data) => {
      if (mounted) setPlans(data);
    });
    return () => {
      mounted = false;
    };
  }, []);

  return plans;
}
