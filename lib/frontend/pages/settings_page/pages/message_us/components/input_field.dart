part of '../message_us_page.dart';

class _InputField extends StatefulWidget {
  const _InputField();

  @override
  State<_InputField> createState() => _InputFieldState();
}

class _InputFieldState extends State<_InputField> {
  final TextEditingController messageController = TextEditingController();
  final TextEditingController contactController = TextEditingController();
  final GlobalKey<FormState> _formKey = GlobalKey<FormState>();

  @override
  void dispose() {
    messageController.dispose();
    contactController.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!(_formKey.currentState?.validate() ?? false)) return;

    final issueService = getIt<GitHubIssueService>();
    final uri = issueService.buildFeedbackUri(
      message: messageController.text,
      contact: contactController.text,
    );

    final launched = await issueService.openIssue(uri);
    if (!mounted) return;

    if (launched) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Opened GitHub to submit your feedback.'),
        ),
      );
    } else {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Could not open browser. Visit github.com/blakejjia/WatMap/issues',
          ),
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Form(
      key: _formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          TextFormField(
            controller: messageController,
            minLines: 5,
            maxLines: 8,
            decoration: const InputDecoration(
              labelText: 'Message',
              hintText: 'Describe your feedback, bug, or suggestion',
              alignLabelWithHint: true,
            ),
            validator: (value) {
              if (value == null || value.trim().isEmpty) {
                return 'Message is required';
              }
              return null;
            },
          ),
          const SizedBox(height: AppSpacing.md),
          TextFormField(
            controller: contactController,
            decoration: const InputDecoration(
              labelText: 'Contact information (optional)',
              hintText: 'Email or GitHub handle',
            ),
          ),
          const SizedBox(height: AppSpacing.lg),
          Align(
            alignment: Alignment.centerRight,
            child: FilledButton.icon(
              onPressed: _submit,
              icon: const Icon(Icons.open_in_new_rounded),
              label: const Text('Open GitHub Issue'),
            ),
          ),
        ],
      ),
    );
  }
}
