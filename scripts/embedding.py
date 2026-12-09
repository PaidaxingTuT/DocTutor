from openai import OpenAI
from app.config import settings

def main() -> None:
    client = OpenAI(
        api_key=settings.embed_api_key,
        base_url=settings.embed_base_url,
    )

    response = client.embeddings.create(
        model=settings.embed_model,
        input="国王",
    )

    vector = response.data[0].embedding
    print(len(vector))
    print(vector)

if __name__ == '__main__':
    main()


