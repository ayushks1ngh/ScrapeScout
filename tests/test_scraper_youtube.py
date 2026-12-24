import json

from scrapescout.scrapers import youtube


def link(url):
    return {'onTap': {'innertubeCommand': {'urlEndpoint': {'url': url}}}}


def page(header, videos=(), **meta):
    meta = {'title': 'Acme TV', 'description': 'Café tours. hi acme@x.io', 'externalId': 'UC' + 'a' * 22,
            'vanityChannelUrl': 'http://www.youtube.com/@acme', **meta}
    data = {'contents': list(videos), 'header': header, 'metadata': {'channelMetadataRenderer': meta}}
    return f'<script>var ytInitialData = {json.dumps(data)};</script>'


# the layouts seen on real pages, 2026-12 and before
NEW_HEADER = {'pageHeaderRenderer': {'rows': [{'text': {'content': '@acme'}},
                                              {'text': {'content': '1.2M6.2K'},
                                               'accessibilityLabel': '1.2 million subscribers, 6.2K videos'}],
              'attribution': [link('https://www.youtube.com/redirect?q=https%3A%2F%2Facme.io'),
                              link('https://www.youtube.com/about')]}}
OLD_HEADER = {'c4TabbedHeaderRenderer': {'subscriberCountText': {'simpleText': '1.2M subscribers'}}}


def test_extracts_channel():
    others = [{'subtitle': '9M subscribers', **link('https://sponsor.example')}]
    p = youtube._extract_channel_data(page(NEW_HEADER, others), '@acme')
    assert p['full_name'] == 'Acme TV' and p['follower_count'] == 1_200_000
    assert p['email'] == 'acme@x.io' and p['username'] == 'acme' and p['bio'].startswith('Café')
    assert p['links'] == ['https://acme.io'] and p['channel_id'] == 'UC' + 'a' * 22


def test_older_header_and_other_ways_to_write_counts():
    assert youtube._extract_channel_data(page(OLD_HEADER), '@acme')['follower_count'] == 1_200_000
    for text, n in (('225K subscribers', 225_000), ('1 subscriber', 1), ('34 thousand subscribers', 34_000)):
        assert youtube._subscribers({'x': [text]}) == n
    assert youtube._subscribers({'x': '6.2K videos'}) == 0


def test_the_pages_own_handle_wins():
    p = youtube._extract_channel_data(page(OLD_HEADER, vanityChannelUrl='http://www.youtube.com/@NewName'), '@old')
    assert p['username'] == 'NewName' and p['profile_url'].endswith('/@NewName')


def test_no_channel_returns_none():
    assert youtube._extract_channel_data('<html></html>', 'x') is None


def test_channel_url_forms():
    assert youtube._channel_url('@a').endswith('/@a')
    assert youtube._channel_url('UC' + 'b' * 22).endswith('/channel/UC' + 'b' * 22)
    assert youtube._channel_url('plain').endswith('/@plain')
