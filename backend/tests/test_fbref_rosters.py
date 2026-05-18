from openmercat.scrape.fbref_rosters import parse_big5_roster_html


def test_parse_big5_roster_html_extracts_player_and_team_ids() -> None:
    html = """
    <table id="stats_standard">
      <tbody>
        <tr>
          <td data-stat="player"><a href="/en/players/dc7f8a28/Cole-Palmer">Cole Palmer</a></td>
          <td data-stat="position">AM</td>
          <td data-stat="team"><a href="/en/squads/cff3d9bb/Chelsea">Chelsea</a></td>
          <td data-stat="comp">eng Premier League</td>
        </tr>
      </tbody>
    </table>
    """

    rows = parse_big5_roster_html(html)

    assert len(rows) == 1
    assert rows[0].league_slug == "premier-league"
    assert rows[0].id_fbref == "dc7f8a28"
    assert rows[0].team_id_fbref == "cff3d9bb"
    assert rows[0].player_name == "Cole Palmer"


def test_parse_big5_roster_html_reads_commented_tables() -> None:
    html = """
    <!--
    <table id="stats_standard">
      <tbody>
        <tr>
          <td data-stat="player"><a href="/en/players/82a9928f/Lamine-Yamal">Lamine Yamal</a></td>
          <td data-stat="position">FW</td>
          <td data-stat="team"><a href="/en/squads/206d90db/Barcelona">Barcelona</a></td>
          <td data-stat="comp">es La Liga</td>
        </tr>
      </tbody>
    </table>
    -->
    """

    rows = parse_big5_roster_html(html)

    assert len(rows) == 1
    assert rows[0].league_slug == "la-liga"
    assert rows[0].id_fbref == "82a9928f"
