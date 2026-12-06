import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult, SealBatch, SealCredential } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

export async function sealWells(
  wellRefs: (string | number)[],
  requestKey: string,
  extra: Record<string, unknown> = {},
): Promise<ActionResult & { entry?: SealBatch | null }> {
  const response = await request('/api/monitor_well/seal-batch', {
    method: 'POST',
    body: JSON.stringify({ well_refs: wellRefs, request_key: requestKey, ...extra }),
  })
  return await response.json()
}

export async function listSealBatches(): Promise<{ items: SealBatch[]; total: number }> {
  const response = await request('/api/monitor_well/seal-batches')
  if (!response.ok) throw new Error('批次封堵联读取失败')
  return await response.json()
}

export async function listSealCredentials(well?: string): Promise<{ items: SealCredential[]; total: number }> {
  const query = well ? `?well=${encodeURIComponent(well)}` : ''
  const response = await request(`/api/monitor_well/seal-credentials${query}`)
  if (!response.ok) throw new Error('封堵凭据读取失败')
  return await response.json()
}

export async function submitSample(
  entryId: number,
  laboratory?: string,
): Promise<ActionResult & { entry?: EntryRow | null }> {
  const response = await request(`/api/groundwater_test/${entryId}/submit`, {
    method: 'POST',
    body: JSON.stringify({ laboratory }),
  })
  return await response.json()
}

export async function returnSample(
  entryId: number,
  remark?: string,
): Promise<ActionResult & { entry?: EntryRow | null }> {
  const response = await request(`/api/groundwater_test/${entryId}/return`, {
    method: 'POST',
    body: JSON.stringify({ remark }),
  })
  return await response.json()
}
