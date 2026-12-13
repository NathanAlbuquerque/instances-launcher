# Instances — Launcher & Gerenciador Nativo de Instâncias (GTK4 / Libadwaita)

[![CI](https://github.com/NathanAlbuquerque/instances-launcher/actions/workflows/ci.yml/badge.svg)](https://github.com/NathanAlbuquerque/instances-launcher/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/NathanAlbuquerque/instances-launcher)](https://github.com/NathanAlbuquerque/instances-launcher/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Aplicativo desktop nativo para Linux (Ubuntu / GNOME) escrito em **Python + GTK4 + Libadwaita** para criar, isolar, personalizar e executar instâncias de Minecraft de forma rápida, leve e sem anúncios.

---

## Principais Recursos

- **Launcher independente (v2.0.0):** inicia o jogo diretamente a partir de cada card, escolhendo automaticamente o **Java adequado** (Java 17 para 1.18–1.20.4, Java 21+ para 1.20.5–1.21+), com suporte a **GPU dedicada NVIDIA (PRIME)**, **GameMode** (`gamemoderun`), flags otimizadas de **G1GC** e **Console de logs ao vivo** com detecção de crash.
- **Gerenciador de Versões integrado:** instala **Vanilla, Forge, NeoForge, Fabric e Quilt** direto das fontes oficiais em `~/.minecraft-shared/versions` (compartilhado entre todas as instâncias para economizar espaço).
- **Instâncias isoladas com capas HiDPI:** cada instância tem seus próprios `mods/`, `config/`, `saves/`, `resourcepacks/`, `shaderpacks/`, versão e limite de RAM — compartilhando apenas `assets/`, `libraries/` e `versions/`.
- **Explorador e Instalador de Modpacks:** busca e instala modpacks direto do **Modrinth** (sem chave) e do **CurseForge** (com API Key gratuita opcional), além de importar arquivos locais `.mrpack` e `.zip` (MultiMC / Prism / CurseForge).
- **Gerenciador de Mods (estilo Mod Menu):** lista todos os `.jar` da instância com ícone, versão, loader e descrição, busca instantânea, switch para ligar/desligar (`.jar` ↔ `.jar.disabled`) e adição/remoção em 1 clique.
- **Exportar e Importar Instâncias:** gera um `.zip` limpo (com nome, descrição, capa, mods e configs — opcionalmente incluindo mundos e configs pessoais) pronto para backup ou envio para amigos.

---

## Instalação Rápida (Ubuntu / Debian)

Baixe o arquivo `.deb` mais recente na aba **[Releases](../../releases/latest)** e instale com:

```bash
sudo apt install ./instances_2.2.0_all.deb
```

O pacote instala automaticamente as dependências do sistema (`python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`, `python3-pil`), o executável `/usr/bin/instances`, o ícone e o atalho no menu de aplicativos.

> Na primeira abertura, se já existir uma pasta `~/.minecraft`, ela é migrada automaticamente para `~/Documents/mods/instances/principal` sem apagar nenhum dado.

---

## Executar a partir do Código-Fonte

```bash
# 1. Dependências de sistema (Ubuntu/Debian)
sudo apt install -y python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-pil

# 2. Clonar o repositório
git clone https://github.com/NathanAlbuquerque/instances-launcher.git
cd instances-launcher

# 3. Instalar biblioteca de execução na pasta vendor/
pip3 install --target ./vendor -r requirements.txt

# 4. Executar
python3 mc_instances.py
```

---

## Estrutura do Projeto

```text
instances-launcher/
├── mc_instances.py        # Interface gráfica nativa (GTK4 / Libadwaita)
├── instance_manager.py    # CRUD de instâncias, symlinks compartilhados e primeira migração
├── launcher_engine.py     # Motor de instalação (Vanilla/Forge/NeoForge/Fabric/Quilt) e execução
├── modpack_installer.py   # Explorador Modrinth/CurseForge e importação/exportação (.mrpack/.zip)
├── mod_manager.py         # Leitor de metadados de .jar e gerenciamento estilo Mod Menu
├── build_deb.sh           # Script para empacotar o aplicativo em .deb
├── icon.svg               # Ícone vetorial do aplicativo
├── requirements.txt       # Dependências Python
└── CONTRIBUTING.md        # Guia prático para contribuir com o projeto
```

---

## Contribuindo

Quer ajudar a melhorar o projeto (novos recursos, correções de bugs ou melhorias de interface)? Confira o guia passo a passo em **[CONTRIBUTING.md](CONTRIBUTING.md)**.

## Licença

Distribuído sob a licença **MIT**. Veja [LICENSE](LICENSE) para mais detalhes.
