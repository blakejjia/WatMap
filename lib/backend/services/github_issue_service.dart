import 'package:url_launcher/url_launcher.dart';

class GitHubIssueService {
  const GitHubIssueService();

  static const String repoOwner = 'blakejjia';
  static const String repoName = 'WatMap';

  Uri buildRouteReportUri({
    required String buildingA,
    required String floorA,
    required String buildingB,
    required String floorB,
    required String pathType,
    String notes = '',
  }) {
    final codeA = buildingA.trim().toUpperCase();
    final codeB = buildingB.trim().toUpperCase();
    final title = '[New Route] $codeA (F$floorA) <-> $codeB (F$floorB) [$pathType]';
    final buffer =
        StringBuffer()
          ..writeln('### Route Details')
          ..writeln('- **Building A**: $codeA (Floor $floorA)')
          ..writeln('- **Building B**: $codeB (Floor $floorB)')
          ..writeln('- **Path Type**: `$pathType`');
    if (notes.trim().isNotEmpty) {
      buffer
        ..writeln()
        ..writeln('### Additional Notes')
        ..writeln(notes.trim());
    }

    return Uri.https('github.com', '/$repoOwner/$repoName/issues/new', {
      'title': title,
      'labels': 'route-report',
      'body': buffer.toString(),
    });
  }

  Uri buildFeedbackUri({required String message, String contact = ''}) {
    final buffer =
        StringBuffer()
          ..writeln('### Feedback')
          ..writeln(message.trim());
    if (contact.trim().isNotEmpty) {
      buffer
        ..writeln()
        ..writeln('### Contact')
        ..writeln(contact.trim());
    }

    return Uri.https('github.com', '/$repoOwner/$repoName/issues/new', {
      'title': '[Feedback] ',
      'labels': 'feedback',
      'body': buffer.toString(),
    });
  }

  Future<bool> openIssue(Uri uri) async {
    return launchUrl(uri, mode: LaunchMode.externalApplication);
  }
}
