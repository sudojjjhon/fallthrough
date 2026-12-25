from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8411/v1", api_key="unused")

answer = client.chat.completions.create(
    model="auto",
    messages=[{"role": "user", "content": "Explain DNS in one sentence."}],
)
print(answer.choices[0].message.content)

stream = client.chat.completions.create(
    model="fast",
    messages=[{"role": "user", "content": "Count to five."}],
    stream=True,
)
for chunk in stream:
    print(chunk.choices[0].delta.content or "", end="", flush=True)
print()
