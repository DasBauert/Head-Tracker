import { useTranslation } from 'react-i18next'

import type { Variant } from '@renderer/nav'

/**
 * Title/description of a page. A variant can override single texts under
 * pages.<id>.<variant>.* (e.g. "Camera" instead of "Cameras" for single).
 */
export function usePageText(
  variant: Variant,
  page: string
): { title: string; description: string } {
  const { t } = useTranslation()
  const pick = (key: string): string =>
    t([`pages.${page}.${variant}.${key}`, `pages.${page}.${key}`])
  return { title: pick('title'), description: pick('description') }
}
