# AfriTranslate

AfriTranslate is the translation workspace in [NLL Universal Professional Editor](https://huggingface.co/spaces/raymuz/NLLUniversalProfessionalEditor). Raymuz maintains this repository as the source archive. Hosting and runtime configuration belong to the existing Hugging Face Space.

The translation engine uses the native G52 checkpoint and its matching tokenizer. It supports 42 direct language directions. Translation between two non-English languages uses an experimental English pivot. Independently verify meaning and terminology before relying on output. Independent accuracy review remains open.

## Model access

[Contact Raymuz](https://huggingface.co/raymuz) to request access to the model. Using the application does not grant permission to download the weights. The application checks the sealed bundle, private runtime key, model manifest, tokenizer and routing configuration. It fails closed when the verified native model is unavailable. There is no external translation provider.

## Code

The translator uses the shared FastAPI host and a Flask-compatible adapter under /afritranslate/. The frontend is isolated in afritranslate/frontend. The backend is in afritranslate/backend. Integration notes describe the editor and presentation workspaces. The Dockerfile in this archive is for the standalone service. The shared Space keeps its own Dockerfile and application entry point.

This source archive includes no weights, runtime secrets, datasets or publication workflow. See LICENSE and NOTICES.md for licensing information.
