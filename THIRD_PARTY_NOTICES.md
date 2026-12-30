# Third-party notices

Syami is released under the [GNU General Public License, version 3](LICENSE); its [README](README.md#license) has the details. It includes or can download the work of others, listed here with their
licences. Nothing here changes the licence of Syami's own code.

## Included in Syami's downloads

**all-MiniLM-L6-v2** (search by meaning), by sentence-transformers: Apache License 2.0. The model files are unchanged. The
licence and a notice are in `models\all-minilm-l6-v2`. It was made from `nreimers/MiniLM-L6-H384-uncased` and
`microsoft/MiniLM-L12-H384-uncased`, both under the MIT License (below), Copyright (c) Microsoft Corporation.
Source: https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2

**Fonts:** SIL Open Font License 1.1. The full text and a notice are beside the fonts, in
`src\syami\interface\desktop\web\assets` (`OFL.txt`, `NOTICE.txt`).

- Figtree: Copyright 2022 The Figtree Project Authors (https://github.com/erikdkennedy/figtree)
- IBM Plex Mono: Copyright © 2017 IBM Corp. with Reserved Font Name "Plex" (https://github.com/IBM/plex)
- Pixelify Sans: Copyright 2021 The Pixelify Sans Project Authors (https://github.com/eifetx/Pixelify-Sans)

## Optional, downloaded only when you ask for them

**Qwen3.5 4B** (the language model): Apache License 2.0, Copyright 2026 Alibaba Cloud. Converted to GGUF and quantized to
Q4_K_M, so not the original weights. Syami's release page holds the file in two parts, with its licence and a notice. The
Apache License 2.0 is also in `models\all-minilm-l6-v2\LICENSE.txt`. Original: https://huggingface.co/Qwen/Qwen3.5-4B

**llama.cpp** b12774 (runs the language model): MIT License (below), Copyright (c) 2023-2026 The ggml authors. Downloaded
from its own release page. It contains parts by others under MIT, BSD-2-Clause, Unlicense, MIT-0 and public-domain terms, and LLVM's
OpenMP library (Apache License 2.0 with LLVM Exceptions), whose licence is installed beside it.
Source: https://github.com/ggml-org/llama.cpp/releases/tag/b12774

**CLIP ViT-B/32, LAION-2B** (visual search): MIT License (below), by LAION and the OpenCLIP authors, Copyright (c) 2012-2021 Gabriel
Ilharco, Mitchell Wortsman, Nicholas Carlini, Rohan Taori, Achal Dave, Vaishaal Shankar, John Miller, Hongseok Namkoong,
Hannaneh Hajishirzi, Ali Farhadi, Ludwig Schmidt. Downloaded unchanged from its own page:
https://huggingface.co/laion/CLIP-ViT-B-32-laion2B-s34B-b79K

Its model card says it is meant as a research output, and that deployed use is currently out of scope because each task needs
testing of its own. Its author [describes this](https://github.com/mlfoundations/open_clip/issues/503) as a strong
recommendation and warning, not a licence condition. Please take it seriously. In Syami it only sorts your own pictures by how well they fit your words, on your computer. Its results can be wrong or
reflect biases of pictures on the web, it works best in English, and it must not be used to recognise faces or to watch
people.

## Python and its packages

Setup installs these from their publishers (python.org, astral.sh and pypi.org); Syami's downloads don't contain them.
`uv.lock` names each version. They are under permissive licences (MIT, BSD, Apache 2.0, PSF and similar); certifi and tqdm
are partly under the Mozilla Public License 2.0. Part of xlrd is under an older BSD-style licence by David Giffin: "This product
includes software developed by David Giffin <david@giffin.org>." Each package's licence is installed with it, in `.venv\Lib\site-packages`, in
the folder ending in `.dist-info`.

## The MIT License

For the components above that name it, with the copyright lines given there:

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation
files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy,
modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software
is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT
HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
