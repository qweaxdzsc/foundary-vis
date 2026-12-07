/** Ant Design 主题配置：与 Studio Reef 色板保持一致（亮色深青 #146b8c / 暗色浅青 #6ecbd3），避免 AntD 默认亮蓝违和。 */
import {theme as antTheme, type ThemeConfig} from 'antd';
import type {VisTheme} from './theme';

const PALETTES = {
 light:{
  page:'#f4f6f8',surface:'#ffffff',ink:'#0f1a1b',muted:'#515963',
  well:'#eef0f3',line:'#dadee3',
  primary:'#146b8c',hover:'#175a75',active:'#174d62',onPrimary:'#ffffff',
  selected:'#edf6f8',selectedHover:'#e2f0f3',selectedInk:'#175a75',selectedEdge:'#1c7f9d',
  danger:['#b32322','#f2e6e4','#d99891'] as const,
  success:['#007136','#eaf2ec','#489666'] as const,
  warning:['#785300','#f2efe9','#9e8e4c'] as const,
 },
 dark:{
  page:'#191919',surface:'#222222',ink:'#ececec',muted:'#9d9d9d',
  well:'#1c1c1c',line:'#303030',
  primary:'#6ecbd3',hover:'#9fe7e7',active:'#54b8c7',onPrimary:'#0f1a1b',
  selected:'#1b2a2e',selectedHover:'#203338',selectedInk:'#9fe7e7',selectedEdge:'#6ecbd3',
  danger:['#d4746b','#2a1b1b','#583633'] as const,
  success:['#5eae76','#19241d','#2e4a37'] as const,
  warning:['#bda15a','#262219','#50462d'] as const,
 },
};

export function visAntdTheme(mode:VisTheme):ThemeConfig{
 const isDark=mode==='dark';
 const c=isDark?PALETTES.dark:PALETTES.light;
 return {
  algorithm:isDark?antTheme.darkAlgorithm:antTheme.defaultAlgorithm,
  token:{
   colorBgLayout:c.page,
   colorBgContainer:c.surface,
   colorBgElevated:c.surface,
   colorText:c.ink,
   colorTextSecondary:c.muted,
   colorTextPlaceholder:c.muted,
   colorPrimary:c.primary,
   colorPrimaryBg:c.selected,
   colorPrimaryBgHover:c.selectedHover,
   colorPrimaryBorder:c.selectedEdge,
   colorPrimaryBorderHover:c.primary,
   colorPrimaryHover:c.hover,
   colorPrimaryActive:c.active,
   colorPrimaryText:c.selectedInk,
   colorPrimaryTextHover:c.selectedInk,
   colorPrimaryTextActive:c.selectedInk,
   colorLink:c.selectedInk,
   colorLinkHover:c.primary,
   colorLinkActive:c.active,
   colorBorder:c.line,
   colorBorderSecondary:c.line,
   colorError:c.danger[0],
   colorErrorText:c.danger[0],
   colorErrorBg:c.danger[1],
   colorErrorBorder:c.danger[2],
   colorSuccess:c.success[0],
   colorSuccessText:c.success[0],
   colorSuccessBg:c.success[1],
   colorSuccessBorder:c.success[2],
   colorWarning:c.warning[0],
   colorWarningText:c.warning[0],
   colorWarningBg:c.warning[1],
   colorWarningBorder:c.warning[2],
   borderRadius:6,
   fontFamily:'Inter,"Noto Sans SC","PingFang SC",system-ui,sans-serif',
  },
  components:{
   Button:{
    primaryColor:c.onPrimary,
    colorPrimary:c.primary,
    colorPrimaryHover:c.hover,
    colorPrimaryActive:c.active,
   },
   Modal:{
    contentBg:c.surface,
    headerBg:c.surface,
    footerBg:c.surface,
    titleColor:c.ink,
   },
   Upload:{
    colorFillAlter:c.well,
   },
  },
 };
}
