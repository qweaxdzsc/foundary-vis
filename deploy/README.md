# 独立 VIS 运维

本仓库当前提供 Python wheel 与本地服务管理工具，安装和回退见 [运行指南](../STANDALONE.md)。没有新增容器、GitOps、Control或Studio生产部署配置。

服务使用一个HTTP/WS入口，内部每会话启动同机Trame/VTK进程。部署需提供VTK可用的渲染环境、明确运行根、可信来源和输出作用域。反向代理需允许WebSocket并保持资源与会话路径；不通过Compute转发。

生产认证、Control授权交接、跨域/WSS与Linux渲染尚需独立设计及实测，不能用本地隔离入口代替。
