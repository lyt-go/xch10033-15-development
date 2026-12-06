/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
  /** 支持批选多口井一起办理封堵（监测井管理）。 */
  batchSeal?: boolean
  /** 办理送检前需要核对批次封堵联（地下水检测）。 */
  sampleVerification?: boolean
}

export type SealCredential = {
  凭据编号: string
  批次编号: string
  井位编号: string
  处置结论: string
  实验室处置: string
  在途样本: {
    样本: string
    轮次: string
    处置: string
    样品编号: string
  }[]
}

export type SealBatch = {
  id: number
  批次编号: string
  请求编号: string
  办理人: string
  办理日期: string
  井位: string[]
  凭据: SealCredential[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
