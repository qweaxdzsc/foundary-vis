/** 明暗主题：宿主只告诉 light/dark，配色由 VIS 自己的两套变量决定；没有宿主时跟随系统。 */
import {useSyncExternalStore} from 'react';
import type {VisTheme} from '../frame/protocol';
export type {VisTheme} from '../frame/protocol';
const query=()=>typeof window!=='undefined'&&window.matchMedia?window.matchMedia('(prefers-color-scheme: dark)'):null;
const subscribe=(notify:()=>void)=>{const media=query();media?.addEventListener('change',notify);return ()=>media?.removeEventListener('change',notify);};
export const systemTheme=():VisTheme=>query()?.matches?'dark':'light';
export const useSystemTheme=()=>useSyncExternalStore(subscribe,systemTheme,()=>'light' as VisTheme);
