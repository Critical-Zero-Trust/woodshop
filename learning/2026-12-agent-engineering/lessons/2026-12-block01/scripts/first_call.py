import anthropic

client = anthropic.Anthropic()

TONE_AND_GUIDELINES="warm, concise"
ticket_content="how many trees in a forest?"

response = client.messages.create(
    model="claude-haiku-5-5",   # Haiku: a good fit for a simple drafting task
    max_tokens=2048,
    system=TONE_AND_GUIDELINES,
    messages=[
        {"role": "user", "content": ticket_content}
    ],
)

#draft = "".join(block.text for block in response.content if block.type == "text")

for block in response.content:
	print(block.type)
	if block.type == "text":
		print(block.text)

print(response.stop_reason)
print(response.usage)
