import { describe, expect, it, vi } from 'vitest'
import { ReportApi } from '../src/api/client'
import { elementDefinitions } from '../src/elements/registry'
import specs from '../../server/src/ai4e_report/modules/analysis/elements.json'

describe('固定快照的整组候选', () => {
  it('原生元素的尺寸、作业数与工具目录保持一致', () => {
    expect(specs).toHaveLength(28)
    expect(specs).toEqual(
      elementDefinitions().map(({ type, name, w, h, minW, minH, jobMin, jobMax }) => ({
        type,
        name,
        w,
        h,
        minW,
        minH,
        jobMin,
        jobMax,
      })),
    )
  })
  function setup() {
    const api = new ReportApi('p','t','https://example.test/report/frame.html')
    const request = vi.spyOn(api,'request')
    return { api, request }
  }
  it('只发送选择与修订，确认仅提交候选编号', async () => {
    const { api, request } = setup()
    const answer = {candidate:'c1',changes:[]}
    request.mockResolvedValue({result:{isError:false,content:[{text:JSON.stringify(answer)}]}})
    const refresh = {request_id:'first',expected_revision:2,elements:['one','two']}
    expect(await api.refreshTool('r','query',{refresh})).toEqual(answer)
    expect(request).toHaveBeenCalledTimes(1)
    const commit = {request_id:'save',expected_revision:2,candidate:'c1'}
    await api.refreshTool('r','apply',commit)
    expect(request.mock.calls.map(c=>c[2])).toEqual([['query',{refresh}],['apply',commit]].map(([name,args])=>
      ({jsonrpc:'2.0',id:1,method:'tools/call',params:{name:'report.'+name,arguments:args}})))
  })
  it.each(['refresh_failed','candidate_expired','source_ambiguous','revision_conflict'])('保留服务端错误 %s 且不自动提交', async code => {
    const {api,request}=setup()
    request.mockResolvedValue({result:{isError:true,content:[{text:JSON.stringify({code,message:'failed',details:{job:'B'}})}]}})
    await expect(api.refreshTool('r','query',{})).rejects.toMatchObject({code,status:code==='revision_conflict'?409:400,details:{job:'B'}})
    expect(request).toHaveBeenCalledTimes(1)
  })
  it('中止预览后不确认候选', async () => {
    const {api,request}=setup()
    const abort=new AbortController()
    request.mockRejectedValue(new Error('aborted'))
    abort.abort()
    await expect(api.refreshTool('r','query',{},abort.signal)).rejects.toThrow('aborted')
    expect(request.mock.calls[0][3]).toBe(abort.signal)
    expect(request).toHaveBeenCalledTimes(1)
  })
})
