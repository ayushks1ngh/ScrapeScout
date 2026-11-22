from app.scrapers import youtube

HTML = ('"channelMetadataRenderer":{"title":"Acme TV"} "description":"hi acme@x.io" '
        '"subscriberCountText":{"simpleText":"1.2M subscribers"} '
        '"canonicalChannelUrl":"https://www.youtube.com/@acme" "channelId":"UC' + 'a' * 22 + '" '
        '"urlEndpoint":{"url":"https://www.youtube.com/redirect?q=https%3A%2F%2Facme.io"} '
        '"urlEndpoint":{"url":"https://www.youtube.com/about"}')


def test_extracts_channel():
    p = youtube._extract_channel_data(HTML, '@acme')
    assert p['full_name'] == 'Acme TV' and p['follower_count'] == 1_200_000
    assert p['email'] == 'acme@x.io' and p['username'] == 'acme'
    assert p['links'] == ['https://acme.io']


def test_no_channel_returns_none():
    assert youtube._extract_channel_data('<html></html>', 'x') is None


def test_channel_url_forms():
    assert youtube._channel_url('@a').endswith('/@a')
    assert youtube._channel_url('UC' + 'b' * 22).endswith('/channel/UC' + 'b' * 22)
    assert youtube._channel_url('plain').endswith('/@plain')
