# PluginStreaming Kodi Repository

Fonte Kodi **https://pluginstreaming.github.io** para instalar e atualizar NEXORA, FILMOM, PLUGINSTREAMING e PLUGINSTREAMING VIP. A atualização NEXORA não modifica os arquivos dos três addons já existentes.

## Instalação no Kodi 19+

NEXORA é distribuído para Kodi 19+ (Python 3), não Kodi 18/Leia. Adicione `https://pluginstreaming.github.io` no Gestor de Arquivos do Kodi. Em **Addons → Instalar de um arquivo ZIP**, escolha `repository.plugnstreaming.vip-1.1.0.zip`. Depois abra **Instalar do repositório → PLUGINSTREAMING Repository → Addons de vídeo → NEXORA**. Se possui o repositório 1.0.0, atualize para 1.1.0; não é necessário um novo instalador para a atualização NEXORA 0.3.0.

Instalador: `https://pluginstreaming.github.io/zips/repository.plugnstreaming.vip-1.1.0.zip`. Versões antigas permanecem disponíveis.

## Addons incluídos

| Addon | ID | Versão |
|---|---|---|
| NEXORA | `plugin.video.nexora` | `0.3.0` (Kodi 19+) |
| FILMOM | `plugin.video.filmom` | `1.0.34` |
| PLUGINSTREAMING | `plugin.video.pluginstreaming` | `1.1.3+matrix` |
| PLUGINSTREAMING VIP | `plugin.video.plugnstreaming` | `2.2.8` |
| PLUGINSTREAMING Repository | `repository.plugnstreaming.vip` | `1.1.0` |

Os manifestos e pacotes dos três addons existentes permanecem inalterados.

## NEXORA 0.3.0

Menu reduzido com TV/EPG, filmes, séries, **BUSCA DE FILMES E SÉRIES**, favoritos, controle parental e servidor ativo. A mensagem de conexão foi removida da tela inicial e o fanart NEXORA aparece atrás das telas e categorias. A busca usa o catálogo completo de filmes/séries do servidor escolhido, com tolerância a maiúsculas/acentos e páginas de 60 resultados. Durante a busca, o logo NEXORA gira enquanto o catálogo é consultado em segundo plano. A primeira consulta depende do provedor.

O cliente digita somente sua senha NEXORA individual na primeira ativação. O acesso é renovado automaticamente nas próximas aberturas sem salvar a senha. Antes de migrar usuários da versão 0.1.1, o proprietário deve substituir no GitHub privado cada cadastro antigo sem `password_tag` por um registro gerado no painel, com senha individual, mesmo código administrativo e revisão maior. Até concluir a migração, usuários antigos continuam no login da versão antiga; a ativação somente por senha da versão 0.2.0 não aceita cadastro sem tag. Depois da migração, o cliente informa sua nova senha uma vez para obter token de dispositivo. O proprietário pode bloquear/expirar/trocar o cadastro na configuração privada.

Não há formulário de usuário/senha IPTV no Kodi: cada servidor usa a conta compartilhada definida pelo proprietário no GitHub **privado**, em `servers.json`, campo `credentials` com `username` e `password`. O addon recebe a conta somente após autenticação. Sem esses campos, mostra aviso de pendência ao administrador. Nenhum token GitHub ou senha de provedor é incluído neste repositório ou no pacote NEXORA.

API/painel: `https://nexoraapi-z2zgwsfx.manus.space`, com painel restrito ao proprietário. O serviço é sob demanda; a primeira conexão após inatividade pode demorar.

## Validação e limites

Addon: 41 testes automatizados **simulados**, compilação Python e validação de ZIP/manifesto. O controle parental usa PIN local com hash e salt; categorias adultas com nomes comuns são detectadas automaticamente e outras podem ser marcadas manualmente. API: 19 testes, TypeScript e build. **Instalação e reprodução em aparelho Kodi real não foram testadas neste ambiente.**

A conta compartilhada pode ser extraída por quem controla um aparelho autenticado e tem limites de conexões simultâneas do provedor. Servidores HTTP não cifram o tráfego com o provedor. Bloquear NEXORA não encerra streams já iniciados nem revoga a conta IPTV; cabe ao provedor/administrador trocar/revogar essa conta quando necessário.
