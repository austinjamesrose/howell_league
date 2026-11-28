// League history: money results and the league-naming tradition.
// Shared by the All-Time $ page and the History page.

// Net winnings per team per season. Update after each Super Bowl.
export const moneyYears = [2025, 2024, 2023, 2022, 2021];

export const moneyData = [
  { team: 'Team Jar-Jar', 2025: 0, 2024: -65, 2023: 360, 2022: 330, 2021: 0, allTime: 625 },
  { team: 'Team BMOC', 2025: 420, 2024: -65, 2023: -180, 2022: -55, 2021: 300, allTime: 420 },
  { team: 'Team TK', 2025: -70, 2024: 390, 2023: -60, 2022: 0, 2021: -50, allTime: 210 },
  { team: 'Team AP', 2025: -70, 2024: 0, 2023: 0, 2022: -55, 2021: -150, allTime: -275 },
  { team: 'Team MOJO', 2025: -70, 2024: -195, 2023: -60, 2022: -55, 2021: -50, allTime: -430 },
  { team: 'Team ROSE', 2025: -210, 2024: -65, 2023: -60, 2022: -165, 2021: -50, allTime: -550 },
];

// The winner collects everyone's dues and last place pays triple, so the
// season's biggest gain is the champion and its biggest loss is last place.
export function seasonResult(year) {
  const rows = moneyData.filter((row) => row[year] !== undefined);
  if (rows.length === 0) return null;
  const byMoney = [...rows].sort((a, b) => b[year] - a[year]);
  const first = byMoney[0];
  const last = byMoney[byMoney.length - 1];
  return {
    champion: { team: first.team, amount: first[year] },
    lastPlace: { team: last.team, amount: last[year] },
  };
}

// Newest first. The Constitution renames the league after each Super Bowl
// for the previous season's worst rostered QB. `earned` describes the season
// that earned the name; 2021's name predates the rule.
export const leagueNames = [
  {
    season: 2026,
    name: 'AR15 League',
    namesake: 'Anthony Richardson',
    renamed: 'Feb 9, 2026',
    earned: { season: 2025, points: '0.26' },
    story:
      'Team Rose took Richardson with the first overall pick of the 2023 Trask League draft. He finished 2025 on Team Rose with 0.26 points, and Rose cut him in April 2026.',
    quote: { text: 'Richardson league sounds great', date: 'Dec 22, 2025' },
  },
  {
    season: 2025,
    name: 'Howell League',
    alsoKnownAs: 'Sammy Howell League',
    namesake: 'Sam Howell',
    renamed: 'Mar 1, 2025',
    earned: { season: 2024, points: '-1.84' },
    story:
      'In the 2021 startup draft, one owner asked to take Howell while he was still in college. Three years later he finished 2024 below zero.',
    quote: { text: 'Can I draft Sam Howell? I need to get young fast', date: 'Aug 27, 2021' },
  },
  {
    season: 2024,
    name: 'Bridgewater League',
    alsoKnownAs: 'Teddy League',
    namesake: 'Teddy Bridgewater',
    renamed: 'Apr 29, 2024',
    earned: { season: 2023, points: '-0.2' },
    story:
      'The rename came during draft weekend, and not everyone noticed. By August the chat was calling it the Teddy League, and nobody could settle on one name.',
    quote: {
      text: 'I must have missed the rename bc I also missed that Teddy was even in the league last year!!',
      date: 'Aug 31, 2024',
    },
  },
  {
    season: 2023,
    name: 'Trask League',
    namesake: 'Kyle Trask',
    renamed: 'Apr 29, 2023',
    earned: { season: 2022, points: '0.92' },
    story:
      'Matt Corral and Drew Lock both finished 2022 with zero points. Trask scraped together less than a point, and the chat ruled that the funnier outcome.',
    quote: { text: 'trask got 1.15 (which is kinda funnier)', date: 'Apr 29, 2023' },
  },
  {
    season: 2022,
    name: 'Mond League',
    namesake: 'Kellen Mond',
    renamed: 'Feb 17, 2022',
    earned: { season: 2021, points: '0.2' },
    story:
      'The tradition starts here. The Mond League Constitution arrived in the chat on Feb 17, 2022, and its first rule named the league for the worst rostered QB. Deshaun Watson sat out all of 2021, so Mond and his 0.2 points took the honor.',
    quote: { text: 'KELLEN MOND BABY LETS GOOOOOOOOOOOO', date: 'Aug 30, 2021, draft night' },
  },
  {
    season: 2021,
    name: 'Haskins League',
    namesake: 'Dwayne Haskins',
    renamed: 'Aug 27, 2021',
    story:
      'The original name, picked during the startup draft before any rules existed. Haskins never made a roster. One owner suggested letting him in the following year.',
    quote: { text: 'This is the best league ever', date: 'Aug 31, 2021' },
  },
];
