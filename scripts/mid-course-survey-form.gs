/**
 * MSB 341 Mid-Course Feedback Survey, Fall 2026.
 *
 * Builds the anonymous Google Form. To run:
 *   1. Go to https://script.google.com and click New project.
 *   2. Replace the contents of Code.gs with this file.
 *   3. Click Run (function: buildSurvey) and approve the permissions.
 *   4. Open View > Logs (or Execution log) for the student link and the edit link.
 *
 * Anonymous by construction: no email collection, no sign-in required, one
 * response per person not enforced (enforcing it would require sign-in).
 * Extra credit runs on a code word shown only on the confirmation page; students
 * enter it in the Canvas extra credit assignment.
 */

var CODE_WORD = 'BEACHHEAD';

function buildSurvey() {
  var form = FormApp.create('MSB 341 Mid-Course Feedback Survey (Fall 2026)');

  form.setDescription(
    'This survey is anonymous. It does not collect your name or email, and you do not ' +
    'need to sign in. It takes about 3 minutes.\n\n' +
    'Your answers shape the last two classes and the next version of this course.\n\n' +
    'Extra credit: the page after you submit shows a code word. Enter it in the ' +
    '"Mid-Course Survey (extra credit)" assignment on Canvas by Mon, Nov 30, 11:59 PM ' +
    'for 5 points.'
  );
  form.setCollectEmail(false);
  form.setLimitOneResponsePerUser(false);
  form.setAllowResponseEdits(false);
  form.setShowLinkToRespondAgain(false);
  form.setProgressBar(false);
  try { form.setRequireLogin(false); } catch (e) { /* only exists on Workspace accounts */ }
  form.setConfirmationMessage(
    'Thank you. Your code word is ' + CODE_WORD + '. Enter it in the ' +
    '"Mid-Course Survey (extra credit)" assignment on Canvas by Mon, Nov 30, 11:59 PM.'
  );

  // 1
  form.addMultipleChoiceItem()
    .setTitle('Before this class, how much had you built with code or AI coding tools?')
    .setChoiceValues(['None', 'A little', 'Some', 'A lot'])
    .setRequired(true);

  // 2
  form.addMultipleChoiceItem()
    .setTitle('Are you currently in Sandbox?')
    .setChoiceValues(['Yes', 'No'])
    .setRequired(true);

  // 3
  form.addMultipleChoiceItem()
    .setTitle('How has the level of the material been for you?')
    .setChoiceValues(['Too basic', 'A bit basic', 'About right', 'A bit advanced', 'Too advanced'])
    .setRequired(true);

  // 4
  var changes = form.addCheckboxItem()
    .setTitle('Which two changes would most help you learn in this class?')
    .setHelpText('Pick up to two.')
    .setChoiceValues([
      'Examples of strong work, so I know what a good sprint looks like',
      'More demos of building something start to finish',
      'More time building in class, with help nearby',
      "Short exercises or quizzes to check what I've learned",
      'Faster feedback on my work',
      "More one-on-one help when I'm stuck",
      'Set milestones each week',
      'Seeing what classmates are building',
      'Help with tools, accounts, and costs',
      'Nothing, keep it as is'
    ])
    .showOtherOption(true);
  changes.setValidation(FormApp.createCheckboxValidation()
    .setHelpText('Pick up to two.')
    .requireSelectAtMost(2)
    .build());

  // 5
  form.addCheckboxItem()
    .setTitle('Which parts of the course have been most valuable so far?')
    .setHelpText('Pick any.')
    .setChoiceValues([
      'Sprints',
      'Sprint reports',
      'In-class lecture',
      'Start of Class Peer Sharing Sessions',
      'Live build time in class',
      'Course book',
      '/learn and the study prompts',
      'Exams and the practice final'
    ])
    .showOtherOption(true);

  // 6
  form.addMultipleChoiceItem()
    .setTitle('How should the sprints be structured?')
    .setChoiceValues([
      'Fully your own project, as now',
      "Your own project, plus applying that week's topic to it",
      'A directed path for those who want one, alongside the choose-your-own path',
      'Mostly directed, with set work each week'
    ]);

  // 7
  form.addMultipleChoiceItem()
    .setTitle('The Start of Class Peer Sharing Sessions should be:')
    .setChoiceValues(['Dropped', 'Kept at about 10 minutes', 'Longer (15 to 20 minutes)']);

  // 8
  form.addCheckboxItem()
    .setTitle('Which would you want more of?')
    .setHelpText('Pick any.')
    .setChoiceValues([
      'Research on the drawbacks and limits of AI',
      'Deciding which tasks to give AI',
      'Making the most of a cheaper plan and managing your token use',
      'Prompt templates or weekly files to load into Claude'
    ]);

  // 9
  form.addScaleItem()
    .setTitle('How likely are you to recommend this course to another student interested in AI or product management?')
    .setBounds(1, 10)
    .setLabels('Not at all likely', 'Extremely likely');

  // 10
  form.addParagraphTextItem()
    .setTitle('What one specific thing would you change, add, or drop, and why?');

  Logger.log('Student link: ' + form.getPublishedUrl());
  Logger.log('Edit link:    ' + form.getEditUrl());
}
