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

Pooh is an open-source 3D director’s workspace.

https://github.com/user-attachments/assets/b564ddd6-0f22-4322-933b-cd2ced8c3c48

English | [中文](docs/README.zh-CN.md)

</div>

Turn any video or image into a 3D world you can step into and direct.

<sub>No new model. No new benchmark. Just for fun.</sub>

## Run

```sh
python -m spatial_harness.workbench --root runs/workbench --port 8766
```

Set up your environment using the [installation guide](docs/INSTALL.md), start Pooh with the [command above](#run), then open <http://127.0.0.1:8766> and choose a connection under **Accounts and connections**.

Scene modeling and directing support Codex, MiniMax Code and DeepSeek Harness account connections. See the [setup guide and feature scope](docs/agent-accounts.md); the new ACP adapters still need validation with your official client and account.
