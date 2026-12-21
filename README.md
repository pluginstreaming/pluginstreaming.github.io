# PluginStreaming Kodi Repository

Fonte Kodi em **https://pluginstreaming.github.io** para instalar e atualizar NEXORA, FILMOM, PLUGINSTREAMING e PLUGINSTREAMING VIP. A inclusão do NEXORA não modifica os arquivos dos três addons já existentes.

## Instalação no Kodi 19+

NEXORA é distribuído para Kodi 19+ (Python 3). Kodi 18/Leia não está incluído. Adicione `https://pluginstreaming.github.io` no Gestor de Arquivos do Kodi. Em **Addons → Instalar de um arquivo ZIP**, escolha `repository.plugnstreaming.vip-1.1.0.zip`. Depois abra **Instalar do repositório → PLUGINSTREAMING Repository → Addons de vídeo → NEXORA**. Se já possui o repositório 1.0.0, atualize para 1.1.0.

O instalador também está em `https://pluginstreaming.github.io/zips/repository.plugnstreaming.vip-1.1.0.zip`. As versões antigas permanecem disponíveis.

## Addons incluídos

| Addon | ID | Versão |
|---|---|---|
| NEXORA | `plugin.video.nexora` | `0.1.1` (Kodi 19+) |
| FILMOM | `plugin.video.filmom` | `1.0.34` |
| PLUGINSTREAMING | `plugin.video.pluginstreaming` | `1.1.3+matrix` |
| PLUGINSTREAMING VIP | `plugin.video.plugnstreaming` | `2.2.8` |
| PLUGINSTREAMING Repository | `repository.plugnstreaming.vip` | `1.1.0` |

Os manifestos e pacotes dos três addons existentes permanecem inalterados.

## Acesso NEXORA

Código/senha NEXORA são administrados pelo proprietário no GitHub privado; cada pessoa fornece a própria conta IPTV no Kodi. A API HTTPS publicada é `https://nexoraapi-z2zgwsfx.manus.space`, com painel restrito ao proprietário. Nenhum token GitHub ou credencial do provedor é incluído no pacote NEXORA.

NEXORA passou por 19 testes automatizados simulados e validações de estrutura. **Instalação/reprodução em aparelho Kodi não foram testadas neste ambiente.** O provedor inicial usa HTTP, e credenciais locais não são criptografadas pelo addon. Revogação de acesso NEXORA não encerra streams já iniciados no provedor.

A versão 0.1.1 corrige a entrada de senha no Kodi: o texto é ocultado durante a digitação sem acionar o modo de criar e repetir uma nova senha.
