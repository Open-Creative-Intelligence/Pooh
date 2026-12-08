<div align="center">

<p>
  <img src="https://raw.githubusercontent.com/Open-Creative-Intelligence/Pooh/01126d0dac119cc1cee498f77a01f428061864d0/docs/logo.png" height="96" align="middle" alt="">
  &nbsp;
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Open-Creative-Intelligence/Pooh/01126d0dac119cc1cee498f77a01f428061864d0/docs/wordmark-light.png">
    <img src="https://raw.githubusercontent.com/Open-Creative-Intelligence/Pooh/01126d0dac119cc1cee498f77a01f428061864d0/docs/wordmark-dark.png" height="56" align="middle" alt="Pooh">
  </picture>
</p>

<h3>Enter a world. Create your own.</h3>

Pooh 是一个开源的 **3D 导演台**。

https://github.com/user-attachments/assets/b564ddd6-0f22-4322-933b-cd2ced8c3c48

[English](../README.md) | 中文

</div>

**拆长视频**、复刻各种镜头的拍法、搭建拍摄场景、预演新动作和新镜头。

## 启动

```sh
python -m spatial_harness.workbench --root runs/workbench --port 8766
```

按[安装指南](INSTALL.md#中文)配置环境，用[上面的命令](#启动)启动 Pooh，再打开 <http://127.0.0.1:8766>，在「账号与连接」里选择服务。

场景建模与导演编排支持 Codex、MiniMax Code 和 DeepSeek Harness 账号连接。在运行 Pooh 的机器上安装官方客户端后，MiniMax 可直接从 Pooh 发起官方网页授权；DeepSeek 先在官方客户端登录，再回到 Pooh 检查连接、选择模型。详见[接入步骤、功能范围与验证情况](agent-accounts.md)。
