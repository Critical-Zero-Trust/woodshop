import anthropic

print("anthropic", anthropic.__version__)
for m in anthropic.Anthropic().models.list():
    print(m.id)
